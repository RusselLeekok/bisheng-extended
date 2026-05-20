import json
import re
import yaml
import copy
from typing import Dict, Any, List

from bisheng.workflow.nodes.base import BaseNode
from bisheng.workflow.common.node import BaseNodeData
from bisheng.tool.domain.services.openapi import OpenApiSchema
from bisheng_langchain.gpts.tools.api_tools.openapi import OpenApiTools


class CustomApiToolNode(BaseNode):
    """
    工作流自定义临时 API 工具节点。
    支持可视化表单构建或 OpenAPI Schema 规范导入。
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 获取创建模式：可视化表单 (form) 或 Schema 导入 (schema)
        self.creation_mode = 'form'
        if self.node_data.tab and isinstance(self.node_data.tab, dict):
            self.creation_mode = self.node_data.tab.get('value', 'form')

    def parse_custom_params(self, raw_params: list) -> dict:
        """
        解析请求参数列表，将变量引用和模板字符串转换为真实值。
        """
        parsed = {}
        for param in raw_params:
            k = param.get('key')
            t = param.get('type')
            v = param.get('value')
            if not k:
                continue
            if t == 'ref' and v:
                # 获取引用变量的值
                parsed[k] = self.get_other_node_variable(v)
            elif v is not None:
                # 解析可能带有模板语法（{{#...#}}）的字符串
                if isinstance(v, str):
                    parsed[k] = self.parse_template_msg(v)
                else:
                    parsed[k] = v
        return parsed

    def parse_template_msg(self, msg: str) -> str:
        """
        解析并替换模板信息中的变量引用
        """
        # 使用 base.py 中的逻辑来替换变量
        msg_template, variables = self.parse_msg_with_variables(msg)
        return msg_template

    def _run(self, unique_id: str) -> Dict[str, Any]:
        # 1. 解析公共鉴权参数
        auth_method = int(self.node_params.get('auth_method', 0))
        auth_type = self.node_params.get('auth_type', 'custom')
        api_key = self.node_params.get('api_key', '')
        api_location = self.node_params.get('api_location', 'header')
        parameter_name = self.node_params.get('parameter_name', '')

        # 解析用户输入的参数 mapping
        raw_api_params = self.node_params.get('api_params', [])
        api_params_parsed = self.parse_custom_params(raw_api_params)

        extra = {}
        server_host = ''

        # 2. 根据创建模式解析 API 定义与参数
        if self.creation_mode == 'schema':
            openapi_schema = self.node_params.get('openapi_schema', '')
            operation_id = self.node_params.get('operation_id', '')

            # 解析 OpenAPI Schema
            try:
                contents = json.loads(openapi_schema)
            except Exception:
                try:
                    contents = yaml.safe_load(openapi_schema)
                except Exception as e:
                    raise Exception(f"解析 OpenAPI Schema 失败: {e}")

            schema = OpenApiSchema(contents)
            server_host = schema.parse_server()
            apis = schema.parse_paths()

            # 根据 operationId 定位特定的 API 定义
            api_spec = None
            if operation_id:
                for one_api in apis:
                    if one_api.get('operationId') == operation_id:
                        api_spec = one_api
                        break
            if not api_spec and apis:
                api_spec = apis[0]

            if not api_spec:
                raise Exception("在 OpenAPI Schema 中未找到有效的 API 端点定义")

            extra = copy.deepcopy(api_spec)
        else:
            # 可视化表单模式 (form)
            server_host = self.node_params.get('server_host', '')
            method = self.node_params.get('method', 'GET')
            path = self.node_params.get('path', '')

            # 评估地址中的模板变量
            server_host = self.parse_template_msg(server_host)
            path = self.parse_template_msg(path)

            # 自动解析路径参数（花括号包裹，如 {id}）
            path_param_names = re.findall(r'\{([^}]+)\}', path)

            # 构建 parameters 的 JSON Schema 结构
            parameters_spec = []
            for k in api_params_parsed.keys():
                if k in path_param_names:
                    param_in = 'path'
                elif method.lower() == 'get':
                    param_in = 'query'
                else:
                    param_in = 'body'

                parameters_spec.append({
                    'name': k,
                    'in': param_in,
                    'required': True,
                    'schema': {
                        'type': 'string'
                    },
                    'description': ''
                })

            extra = {
                'path': path,
                'method': method.lower(),
                'parameters': parameters_spec,
                'operationId': 'temp_api_call',
                'server_host': server_host
            }

        # 3. 注入鉴权扩展参数
        extra['api_location'] = api_location
        extra['parameter_name'] = parameter_name

        # 4. 构建 OpenApiTools 参数结构并执行同步请求
        tool_params = OpenApiSchema.parse_openapi_tool_params(
            name=extra.get('operationId', 'temp_api_call'),
            description=extra.get('description', ''),
            extra=extra,
            server_host=server_host,
            auth_method=auth_method,
            auth_type=auth_type,
            api_key=api_key
        )
        tool_params['api_location'] = api_location
        tool_params['parameter_name'] = parameter_name

        # 创建工具并运行
        openapi_tool = OpenApiTools.get_api_tool(name='temp_api_call', **tool_params)
        resp_text = openapi_tool.run(api_params_parsed)

        # 5. 反序列化响应数据
        try:
            output_json = json.loads(resp_text)
        except Exception:
            output_json = resp_text

        return {
            "output": output_json
        }

    def parse_log(self, unique_id: str, result: dict) -> Any:
        # 记录运行日志
        raw_api_params = self.node_params.get('api_params', [])
        api_params_parsed = self.parse_custom_params(raw_api_params)

        ret = [
            {
                "key": k,
                "value": v,
                "type": "params"
            } for k, v in api_params_parsed.items()
        ]
        ret.append({
            "key": "output",
            "value": result.get("output", ''),
            "type": "params"
        })
        return [ret]
