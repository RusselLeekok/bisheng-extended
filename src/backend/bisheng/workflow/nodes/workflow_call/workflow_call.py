import copy
import contextvars
import json
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from typing import Any, Dict, List
from loguru import logger

from bisheng.common.services.config_service import settings
from bisheng.database.models.flow_version import FlowVersionDao
from bisheng.workflow.callback.base_callback import BaseCallback
from bisheng.workflow.common.workflow import WorkflowStatus
from bisheng.workflow.nodes.base import BaseNode

class SilentCallback(BaseCallback):
    """
    静默回调处理器，用于子工作流执行时避免向前端推送内部节点的事件日志
    """
    pass

class WorkflowCallNode(BaseNode):
    """
    调用子工作流节点
    支持在当前工作流中同步运行另一个已发布的子工作流，并传递参数与捕获输出。
    """
    DEFAULT_TIMEOUT_SECONDS = 300

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def _resolve_value(self, val: Any) -> Any:
        """
        解析参数值。如果是包含主工作流占位符变量的字符串，则替换为真实的值。
        """
        if isinstance(val, str) and '{{#' in val:
            new_val, _ = self.parse_msg_with_variables(val)
            return new_val
        return val

    def _resolve_param_item(self, item: dict) -> tuple[str, Any] | None:
        if not isinstance(item, dict) or 'key' not in item:
            return None
        key = str(item.get('key') or '').strip()
        if not key:
            return None
        value = item.get('value')
        if item.get('type') == 'ref':
            if not value:
                raise Exception(f"子工作流参数 {key} 未选择引用变量")
            return key, self._normalize_input_value(key, self.get_other_node_variable(value), item.get('input_type'))
        return key, self._normalize_input_value(key, self._resolve_value(value), item.get('input_type'))

    def _normalize_input_value(self, key: str, value: Any, input_type: str | None = None) -> Any:
        if input_type != 'file':
            return value
        if value is None or value == '':
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                raise Exception(self._build_file_param_error(key))
            if isinstance(parsed, list):
                return parsed
        raise Exception(self._build_file_param_error(key))

    @staticmethod
    def _build_file_param_error(key: str) -> str:
        return (
            f"子工作流文件参数 {key} 需要传入文件路径/URL 数组。"
            "如果该参数引用的是父工作流表单输入上传的文件，请检查父表单文件项的文件处理策略："
            "当前可能选择了“解析文件内容”，这会得到文本内容，不能作为文件参数传给子工作流；"
            "请改为“不解析/保留原始文件”，并在调用工作流节点中引用对应的文件路径变量名称。"
            "也可以直接输入文件路径/URL 的 JSON 数组。"
        )

    @staticmethod
    def _is_empty_required_value(value: Any) -> bool:
        return value is None or value == '' or value == [] or value == {}

    @staticmethod
    def _get_node_data(node: dict) -> tuple[str, dict]:
        node_type = node.get('type')
        node_data = node
        if 'data' in node:
            node_type = node['data'].get('type', node_type)
            node_data = node['data']
        return node_type, node_data

    @staticmethod
    def _get_input_tab(node_data: dict) -> str:
        tab = node_data.get('tab') or {}
        if isinstance(tab, dict):
            return tab.get('value') or ''
        return tab or ''

    @staticmethod
    def _find_node_param(node_data: dict, key: str) -> dict | None:
        for group in node_data.get('group_params') or []:
            for param in group.get('params') or []:
                if param.get('key') == key:
                    return param
        return None

    def _get_required_input_keys(self, workflow_data: dict) -> list[str]:
        required_keys = []
        for node in workflow_data.get('nodes') or []:
            node_type, node_data = self._get_node_data(node)
            if node_type != 'input':
                continue
            tab = self._get_input_tab(node_data)
            if tab == 'dialog_input':
                required_keys.append('user_input')
            elif tab == 'form_input':
                form_input = self._find_node_param(node_data, 'form_input')
                form_items = form_input.get('value') if form_input else []
                if not isinstance(form_items, list):
                    continue
                for form_item in form_items:
                    key = str(form_item.get('key') or '').strip()
                    if key and form_item.get('required'):
                        required_keys.append(key)
        return list(dict.fromkeys(required_keys))

    def _get_input_type_map(self, workflow_data: dict) -> dict[str, str]:
        input_type_map = {}
        for node in workflow_data.get('nodes') or []:
            node_type, node_data = self._get_node_data(node)
            if node_type != 'input' or self._get_input_tab(node_data) != 'form_input':
                continue
            form_input = self._find_node_param(node_data, 'form_input')
            form_items = form_input.get('value') if form_input else []
            if not isinstance(form_items, list):
                continue
            for form_item in form_items:
                key = str(form_item.get('key') or '').strip()
                if key:
                    input_type_map[key] = form_item.get('type') or ''
        return input_type_map

    def _normalize_resolved_params_by_schema(self, workflow_data: dict, resolved_params: dict):
        input_type_map = self._get_input_type_map(workflow_data)
        for key, input_type in input_type_map.items():
            if key in resolved_params:
                resolved_params[key] = self._normalize_input_value(key, resolved_params[key], input_type)

    def _validate_required_params(self, workflow_data: dict, resolved_params: dict):
        missing_keys = [
            key for key in self._get_required_input_keys(workflow_data)
            if key not in resolved_params or self._is_empty_required_value(resolved_params.get(key))
        ]
        if missing_keys:
            raise Exception(f"子工作流必填参数未配置或为空: {', '.join(missing_keys)}")

    def _validate_sub_flow_config(self, workflow_data: dict):
        model_required_nodes = {'llm', 'agent', 'rag'}
        missing_model_nodes = []
        for node in workflow_data.get('nodes') or []:
            node_type, node_data = self._get_node_data(node)
            if node_type not in model_required_nodes:
                continue
            model_param = self._find_node_param(node_data, 'model_id')
            model_id = model_param.get('value') if model_param else None
            if self._is_empty_required_value(model_id):
                missing_model_nodes.append(node_data.get('name') or node_data.get('id') or node_type)
        if missing_model_nodes:
            raise Exception(f"子工作流模型未配置，请先在子工作流节点中选择模型: {', '.join(missing_model_nodes)}")

    def _get_timeout_seconds(self) -> int:
        value = self.node_params.get('timeout', self.DEFAULT_TIMEOUT_SECONDS)
        try:
            timeout_seconds = int(value)
        except (TypeError, ValueError):
            return self.DEFAULT_TIMEOUT_SECONDS
        return timeout_seconds if timeout_seconds > 0 else self.DEFAULT_TIMEOUT_SECONDS

    def _create_sub_flow(self, **kwargs):
        from bisheng.workflow.graph.workflow import Workflow
        return Workflow(**kwargs)

    def _run_sub_flow(self, sub_flow, resolved_params: dict) -> tuple[str, str]:
        from bisheng.workflow.common.node import NodeType

        status, reason = sub_flow.run()

        # 解决子工作流等待输入（INPUT）状态卡死问题
        max_input_attempts = 10
        attempts = 0
        while status == WorkflowStatus.INPUT.value:
            attempts += 1
            if attempts > max_input_attempts:
                raise Exception("子工作流交互输入次数过多，可能存在死循环或未配置的必填输入节点。")

            # 获取当前需要输入的节点
            state = sub_flow.graph_engine.graph.get_state(sub_flow.graph_engine.graph_config)
            next_nodes = state.next

            input_data = {}
            has_input_node = False
            for node_id in next_nodes:
                node_instance = sub_flow.graph_engine.nodes_map.get(node_id)
                if node_instance and node_instance.type == NodeType.INPUT.value:
                    has_input_node = True
                    node_input_data = {}
                    if hasattr(node_instance, 'is_dialog_input') and node_instance.is_dialog_input():
                        if 'user_input' in resolved_params:
                            node_input_data['user_input'] = resolved_params['user_input']
                    else:
                        params_map = getattr(node_instance, '_node_params_map', {})
                        for key in params_map.keys():
                            if key in resolved_params:
                                node_input_data[key] = resolved_params[key]
                    input_data[node_id] = node_input_data
                elif node_instance and node_instance.type == NodeType.FAKE_OUTPUT.value:
                    if node_instance.get_input_schema():
                        raise Exception("子工作流包含需要用户交互的输出节点，调用工作流节点不支持自动处理该交互。")

            if not has_input_node:
                # 若被挂起并非因为 input 节点（例如 fake_output 节点触发的等待），则直接传入空 dict 继续推进流程
                status, reason = sub_flow.run({})
            else:
                status, reason = sub_flow.run(input_data)

        return status, reason

    def _run_sub_flow_with_timeout(self, sub_flow, resolved_params: dict, timeout_seconds: int) -> tuple[str, str]:
        executor = ThreadPoolExecutor(max_workers=1)
        context = contextvars.copy_context()
        future = executor.submit(context.run, self._run_sub_flow, sub_flow, resolved_params)
        try:
            return future.result(timeout=timeout_seconds)
        except FutureTimeoutError as e:
            try:
                sub_flow.stop()
            except Exception:
                logger.exception(f"子工作流超时后停止失败: timeout={timeout_seconds}")
            future.cancel()
            raise TimeoutError(f"子工作流执行超过超时时间 {timeout_seconds} 秒") from e
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _run(self, unique_id: str):
        sub_flow_id = self.node_params.get('sub_flow_id')
        if not sub_flow_id:
            raise Exception("子工作流ID未配置，请在节点属性中选择要调用的工作流。")

        # 1. 权限校验
        if self.user_id:
            from bisheng.database.models.flow import FlowDao, FlowType
            from bisheng.user.domain.models.user_role import UserRoleDao
            from bisheng.database.models.role_access import RoleAccessDao, AccessType

            flow_info = FlowDao.get_flow_by_id(sub_flow_id)
            if not flow_info:
                raise Exception("目标子工作流不存在或已被删除。")

            if flow_info.flow_type != FlowType.WORKFLOW.value:
                raise Exception("目标资源不是工作流，无法通过调用工作流节点执行。")

            if flow_info.user_id != self.user_id:
                user_role = UserRoleDao.get_user_roles(self.user_id)
                is_admin = False
                flow_id_extra = []
                if user_role:
                    role_ids = [role.role_id for role in user_role]
                    if 1 in role_ids:
                        is_admin = True
                    else:
                        role_access = RoleAccessDao.get_role_access(role_ids, AccessType.WORKFLOW)
                        if role_access:
                            flow_id_extra = [access.third_id for access in role_access]

                if not is_admin and sub_flow_id not in flow_id_extra:
                    raise Exception("您没有该子工作流的访问或执行权限。")

        # 2. 解析入参并处理兼容性
        resolved_params = {}
        sub_flow_params = self.node_params.get('sub_flow_params') or []
        if isinstance(sub_flow_params, list):
            for item in sub_flow_params:
                resolved_item = self._resolve_param_item(item)
                if resolved_item:
                    key, value = resolved_item
                    resolved_params[key] = value
                elif isinstance(item, str) and '=' in item:
                    parts = item.split('=', 1)
                    resolved_params[parts[0].strip()] = self._resolve_value(parts[1].strip())
        elif isinstance(sub_flow_params, dict):
            for k, v in sub_flow_params.items():
                resolved_params[k] = self._resolve_value(v)

        # 3. 从 FlowVersionDao 中获取当前子工作流的发布版定义，如果未发布则获取最新任意保存的版本
        version_info = FlowVersionDao.get_version_by_flow(sub_flow_id)
        if not version_info:
            version_info = FlowVersionDao.get_latest_version_by_flow(sub_flow_id)
        if not version_info:
            raise Exception(f"未找到子工作流 {sub_flow_id} 的任何可用版本，请确保该子工作流存在并已保存。")
        
        sub_flow_data = copy.deepcopy(version_info.data)
        self._normalize_resolved_params_by_schema(sub_flow_data, resolved_params)
        self._validate_required_params(sub_flow_data, resolved_params)
        self._validate_sub_flow_config(sub_flow_data)
        
        # 4. 将解析后的变量参数映射替换到子工作流的输入节点默认值/配置值中
        if 'nodes' in sub_flow_data:
            for node in sub_flow_data['nodes']:
                node_type = node.get('type')
                node_data = node
                if 'data' in node:
                    node_type = node['data'].get('type', node_type)
                    node_data = node['data']

                if node_type == 'input':
                    # 遍历 group_params 寻找到对应的参数配置并替换
                    group_params = node_data.get('group_params') or []
                    for group in group_params:
                        params = group.get('params') or []
                        for param in params:
                            if param.get('key') == 'user_input':
                                # 对话类型输入替换
                                if 'user_input' in resolved_params:
                                    param['value'] = resolved_params['user_input']
                            elif param.get('key') == 'form_input':
                                # 表单类型输入替换
                                form_inputs = param.get('value') or []
                                if isinstance(form_inputs, list):
                                    for form_item in form_inputs:
                                        f_key = form_item.get('key')
                                        if f_key in resolved_params:
                                            form_item['value'] = resolved_params[f_key]
                                            # 如果是 text 类型，还需要修改 default_value
                                            if form_item.get('type') == 'text':
                                                form_item['default_value'] = resolved_params[f_key]

        # 5. 实例化子工作流
        sub_flow_conf = settings.get_workflow_conf()
        sub_flow_name = version_info.name or f"sub_flow_{sub_flow_id}"
        
        logger.info(f"开始同步调用子工作流: id={sub_flow_id}, name={sub_flow_name}, params={resolved_params}")
        timeout_seconds = self._get_timeout_seconds()
        
        sub_flow = self._create_sub_flow(
            workflow_id=sub_flow_id,
            workflow_name=sub_flow_name,
            user_id=self.user_id,
            workflow_data=sub_flow_data,
            async_mode=False,
            max_steps=sub_flow_conf.max_steps,
            timeout=sub_flow_conf.timeout,
            callback=SilentCallback()
        )
        
        # 6. 执行子工作流
        status, reason = self._run_sub_flow_with_timeout(sub_flow, resolved_params, timeout_seconds)
        
        logger.info(f"子工作流 {sub_flow_id} 执行结束. 状态={status}, 原因={reason}")
        
        if status == WorkflowStatus.FAILED.value:
            raise Exception(f"子工作流执行失败: {reason}")
            
        # 6. 收集并提取子工作流的所有输出节点的输出消息作为本节点的输出结果
        output_node_ids = []
        for node in sub_flow_data.get('nodes', []):
            node_type = node.get('type')
            node_id = node.get('id')
            if 'data' in node:
                node_type = node['data'].get('type', node_type)
                node_id = node['data'].get('id', node_id)
            if node_type == 'output' and node_id:
                output_node_ids.append(node_id)
                
        output_messages = []
        state = sub_flow.graph_engine.graph_state
        for node_id in output_node_ids:
            msg = state.get_variable(node_id, 'message')
            if msg:
                output_messages.append(str(msg))
                
        final_output = "\n".join(output_messages)
        
        return {
            "output": final_output
        }

    def parse_log(self, unique_id: str, result: dict) -> Any:
        ret = []
        sub_flow_id = self.node_params.get('sub_flow_id')
        ret.append({
            "key": "sub_flow_id",
            "value": sub_flow_id,
            "type": "params"
        })
        ret.append({
            "key": "output",
            "value": result.get("output", ''),
            "type": "params"
        })
        return [ret]
