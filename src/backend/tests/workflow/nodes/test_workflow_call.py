import pytest
import time
from unittest.mock import MagicMock, patch

mock_workflow_class = None

@pytest.fixture(autouse=True)
def mock_workflow_fixture(monkeypatch):
    global mock_workflow_class
    mock_workflow_class = MagicMock()

    def mock_create_sub_flow(self, **kwargs):
        return mock_workflow_class(**kwargs)

    monkeypatch.setattr(WorkflowCallNode, '_create_sub_flow', mock_create_sub_flow)
    yield mock_workflow_class

# 导入其它必要的模块
from bisheng.workflow.common.node import BaseNodeData
from bisheng.workflow.common.node import BaseNodeData
from bisheng.workflow.nodes.workflow_call.workflow_call import WorkflowCallNode, SilentCallback
from bisheng.workflow.common.workflow import WorkflowStatus

@pytest.fixture(autouse=True)
def setup_default_mocks():
    """
    自动重置 Mock
    """
    mock_workflow_class.reset_mock()

def create_mock_node(sub_flow_id, sub_flow_params):
    node_data = BaseNodeData(
        id="workflow_call_test",
        type="workflow_call",
        name="调用工作流",
        group_params=[]
    )
    node = WorkflowCallNode(
        node_data=node_data,
        workflow_id="wf_parent_123",
        user_id=123,
        graph_state=MagicMock(),
        target_edges=[],
        max_steps=10,
        callback=MagicMock(),
        workflow_name="父工作流"
    )
    node.node_params = {
        "sub_flow_id": sub_flow_id,
        "sub_flow_params": sub_flow_params
    }
    return node


def test_workflow_call_timeout_defaults_to_300_seconds():
    node = create_mock_node("wf_child_timeout", [])
    assert node._get_timeout_seconds() == 300

    node.node_params["timeout"] = 120
    assert node._get_timeout_seconds() == 120

    node.node_params["timeout"] = ""
    assert node._get_timeout_seconds() == 300


def test_workflow_call_run_timeout():
    node = create_mock_node("wf_child_timeout", [])

    def slow_run(*args, **kwargs):
        time.sleep(0.05)
        return WorkflowStatus.SUCCESS.value, "Success"

    node._run_sub_flow = slow_run
    sub_flow = MagicMock()

    with pytest.raises(TimeoutError, match="子工作流执行超过超时时间 0.01 秒"):
        node._run_sub_flow_with_timeout(sub_flow, {}, 0.01)

    sub_flow.stop.assert_called_once()

@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_run_success(mock_get_version, mock_get_flow):
    # 模拟工作流存在且拥有者是当前用户
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    # 重置 mock
    mock_workflow_class.reset_mock()

    # 模拟 FlowVersionDao.get_version_by_flow 返回的数据
    mock_version = MagicMock()
    mock_version.name = "子工作流 A"
    mock_version.data = {
        "nodes": [
            {
                "id": "input_node_1",
                "type": "input",
                "data": {
                    "type": "input",
                    "group_params": [
                        {
                            "name": "接收文本",
                            "params": [
                                {
                                    "key": "user_input",
                                    "value": ""
                                }
                            ]
                        }
                    ]
                }
            },
            {
                "id": "output_node_1",
                "type": "output",
                "data": {
                    "type": "output",
                    "id": "output_node_1",
                    "group_params": []
                }
            }
        ]
    }
    mock_get_version.return_value = mock_version

    # 模拟 Workflow 实例执行
    mock_sub_flow = MagicMock()
    mock_sub_flow.run.return_value = (WorkflowStatus.SUCCESS.value, "Success")
    # 模拟其 graph_state 获取 output_node_1 的 message 变量的值
    mock_sub_flow.graph_engine.graph_state.get_variable.side_effect = lambda node_id, var_name: "子工作流的最终响应" if node_id == "output_node_1" and var_name == "message" else None
    mock_workflow_class.return_value = mock_sub_flow

    # 测试基础入参映射 (user_input)
    node = create_mock_node(
        sub_flow_id="wf_child_abc",
        sub_flow_params=[
            {"key": "user_input", "value": "来自父工作流的提问"}
        ]
    )
    
    result = node._run("exec_123")
    
    assert result == {"output": "子工作流的最终响应"}
    
    # 验证子工作流的输入被替换
    # 获取调用 Workflow 时传入的 kwargs
    mock_workflow_class.assert_called_once()
    called_kwargs = mock_workflow_class.call_args[1]  # 获取 kwargs 字典
    called_workflow_data = called_kwargs.get("workflow_data")
    assert called_workflow_data is not None
    
    # 确认传入的 value 已经被替换为 "来自父工作流的提问"
    input_node = next(n for n in called_workflow_data["nodes"] if n["id"] == "input_node_1")
    user_input_param = input_node["data"]["group_params"][0]["params"][0]
    assert user_input_param["value"] == "来自父工作流的提问"

@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_form_input_mapping(mock_get_version, mock_get_flow):
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    # 重置 mock
    mock_workflow_class.reset_mock()

    # 模拟表单输入的子工作流
    mock_version = MagicMock()
    mock_version.name = "表单子工作流"
    mock_version.data = {
        "nodes": [
            {
                "id": "input_node_form",
                "type": "input",
                "data": {
                    "type": "input",
                    "group_params": [
                        {
                            "name": "",
                            "params": [
                                {
                                    "key": "form_input",
                                    "value": [
                                        {"key": "name", "type": "text", "value": "", "default_value": ""},
                                        {"key": "age", "type": "number", "value": 0}
                                    ]
                                }
                            ]
                        }
                    ]
                }
            },
            {
                "id": "output_node_1",
                "type": "output",
                "data": {
                    "type": "output",
                    "id": "output_node_1",
                    "group_params": []
                }
            }
        ]
    }
    mock_get_version.return_value = mock_version

    mock_sub_flow = MagicMock()
    mock_sub_flow.run.return_value = (WorkflowStatus.SUCCESS.value, "Success")
    mock_sub_flow.graph_engine.graph_state.get_variable.return_value = "测试成功"
    mock_workflow_class.return_value = mock_sub_flow

    node = create_mock_node(
        sub_flow_id="wf_child_form",
        sub_flow_params=[
            {"key": "name", "value": "张三"},
            {"key": "age", "value": 25}
        ]
    )

    result = node._run("exec_456")
    assert result == {"output": "测试成功"}

    # 验证子工作流的表单输入被替换
    called_workflow_data = mock_workflow_class.call_args[1].get("workflow_data")
    input_node = next(n for n in called_workflow_data["nodes"] if n["id"] == "input_node_form")
    form_input_param = input_node["data"]["group_params"][0]["params"][0]
    
    # 确认参数映射是否修改正确
    form_items = form_input_param["value"]
    name_item = next(item for item in form_items if item["key"] == "name")
    age_item = next(item for item in form_items if item["key"] == "age")
    assert name_item["value"] == "张三"
    assert name_item["default_value"] == "张三"
    assert age_item["value"] == 25

@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_latest_version_by_flow')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_missing_flow(mock_get_version, mock_get_latest_version, mock_get_flow):
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    mock_get_version.return_value = None
    mock_get_latest_version.return_value = None
    node = create_mock_node(sub_flow_id="nonexistent_id", sub_flow_params=[])
    
    with pytest.raises(Exception) as exc_info:
        node._run("exec_err")
    assert "未找到子工作流 nonexistent_id 的任何可用版本" in str(exc_info.value)

@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_latest_version_by_flow')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_unpublished_fallback(mock_get_version, mock_get_latest_version, mock_get_flow):
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    # 重置 mock
    mock_workflow_class.reset_mock()
    
    # 模拟 get_version_by_flow 返回 None（没有已发布的版本）
    mock_get_version.return_value = None
    
    # 模拟 get_latest_version_by_flow 返回一个未发布的草稿版本
    mock_version = MagicMock()
    mock_version.name = "未发布的草稿工作流"
    mock_version.data = {
        "nodes": [
            {
                "id": "input_node_1",
                "type": "input",
                "data": {
                    "type": "input",
                    "group_params": [
                        {
                            "name": "接收文本",
                            "params": [
                                {
                                    "key": "user_input",
                                    "value": ""
                                }
                            ]
                        }
                    ]
                }
            },
            {
                "id": "output_node_1",
                "type": "output",
                "data": {
                    "type": "output",
                    "id": "output_node_1",
                    "group_params": []
                }
            }
        ]
    }
    mock_get_latest_version.return_value = mock_version

    mock_sub_flow = MagicMock()
    mock_sub_flow.run.return_value = (WorkflowStatus.SUCCESS.value, "Success")
    mock_sub_flow.graph_engine.graph_state.get_variable.return_value = "草稿工作流运行结果"
    mock_workflow_class.return_value = mock_sub_flow

    node = create_mock_node(
        sub_flow_id="wf_unpublished_111",
        sub_flow_params=[
            {"key": "user_input", "value": "测试未发布"}
        ]
    )

    result = node._run("exec_789")
    assert result == {"output": "草稿工作流运行结果"}
    
    mock_get_version.assert_called_once_with("wf_unpublished_111")
    mock_get_latest_version.assert_called_once_with("wf_unpublished_111")


@patch('bisheng.database.models.role_access.RoleAccessDao.get_role_access')
@patch('bisheng.user.domain.models.user_role.UserRoleDao.get_user_roles')
@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
def test_workflow_call_permission_denied(mock_get_flow, mock_get_roles, mock_get_access):
    # 目标工作流存在，但所有者为 456，当前用户为 123
    mock_flow = MagicMock()
    mock_flow.user_id = 456
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    # 当前用户不是管理员，且没有任何授权
    mock_get_roles.return_value = []
    mock_get_access.return_value = []

    node = create_mock_node(sub_flow_id="wf_child_other", sub_flow_params=[])

    with pytest.raises(Exception) as exc_info:
        node._run("exec_denied")
    assert "您没有该子工作流的访问或执行权限" in str(exc_info.value)


@patch('bisheng.user.domain.models.user_role.UserRoleDao.get_user_roles')
@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_permission_approved_admin(mock_get_version, mock_get_flow, mock_get_roles):
    mock_flow = MagicMock()
    mock_flow.user_id = 456
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    # 当前用户为管理员
    mock_role = MagicMock()
    mock_role.role_id = 1
    mock_get_roles.return_value = [mock_role]

    # 其它 mock
    mock_version = MagicMock()
    mock_version.name = "子工作流"
    mock_version.data = {
        "nodes": [
            {
                "id": "output_node_1",
                "type": "output",
                "data": {
                    "type": "output",
                    "id": "output_node_1"
                }
            }
        ]
    }
    mock_get_version.return_value = mock_version

    mock_sub_flow = MagicMock()
    mock_sub_flow.run.return_value = (WorkflowStatus.SUCCESS.value, "Success")
    mock_sub_flow.graph_engine.graph_state.get_variable.side_effect = lambda node_id, var_name: "admin_ok" if node_id == "output_node_1" and var_name == "message" else None
    mock_workflow_class.return_value = mock_sub_flow

    node = create_mock_node(sub_flow_id="wf_child_other", sub_flow_params=[])
    result = node._run("exec_admin")
    assert result == {"output": "admin_ok"}


@patch('bisheng.database.models.role_access.RoleAccessDao.get_role_access')
@patch('bisheng.user.domain.models.user_role.UserRoleDao.get_user_roles')
@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_permission_approved_by_access(mock_get_version, mock_get_flow, mock_get_roles, mock_get_access):
    mock_flow = MagicMock()
    mock_flow.user_id = 456
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    # 当前用户不是管理员 (role_id=2)
    mock_role = MagicMock()
    mock_role.role_id = 2
    mock_get_roles.return_value = [mock_role]

    # 但是 RoleAccess 授权了该 sub_flow_id
    mock_access = MagicMock()
    mock_access.third_id = "wf_child_other"
    mock_get_access.return_value = [mock_access]

    # 其它 mock
    mock_version = MagicMock()
    mock_version.name = "子工作流"
    mock_version.data = {
        "nodes": [
            {
                "id": "output_node_1",
                "type": "output",
                "data": {
                    "type": "output",
                    "id": "output_node_1"
                }
            }
        ]
    }
    mock_get_version.return_value = mock_version

    mock_sub_flow = MagicMock()
    mock_sub_flow.run.return_value = (WorkflowStatus.SUCCESS.value, "Success")
    mock_sub_flow.graph_engine.graph_state.get_variable.side_effect = lambda node_id, var_name: "access_ok" if node_id == "output_node_1" and var_name == "message" else None
    mock_workflow_class.return_value = mock_sub_flow

    node = create_mock_node(sub_flow_id="wf_child_other", sub_flow_params=[])
    result = node._run("exec_access")
    assert result == {"output": "access_ok"}


@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_string_params_compatibility(mock_get_version, mock_get_flow):
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    mock_version = MagicMock()
    mock_version.name = "参数兼容工作流"
    mock_version.data = {
        "nodes": [
            {
                "id": "input_node_1",
                "type": "input",
                "data": {
                    "type": "input",
                    "group_params": [
                        {
                            "name": "接收文本",
                            "params": [
                                {
                                    "key": "user_input",
                                    "value": ""
                                }
                            ]
                        }
                    ]
                }
            }
        ]
    }
    mock_get_version.return_value = mock_version

    mock_sub_flow = MagicMock()
    mock_sub_flow.run.return_value = (WorkflowStatus.SUCCESS.value, "Success")
    mock_workflow_class.return_value = mock_sub_flow

    node = create_mock_node(
        sub_flow_id="wf_child_compat",
        sub_flow_params=["user_input=旧格式文本数据"]
    )
    node._run("exec_compat")

    called_workflow_data = mock_workflow_class.call_args[1].get("workflow_data")
    input_node = next(n for n in called_workflow_data["nodes"] if n["id"] == "input_node_1")
    user_input_param = input_node["data"]["group_params"][0]["params"][0]
    assert user_input_param["value"] == "旧格式文本数据"


@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_input_auto_resume(mock_get_version, mock_get_flow):
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    mock_version = MagicMock()
    mock_version.name = "带输入挂起的工作流"
    mock_version.data = {
        "nodes": [
            {
                "id": "output_node_1",
                "type": "output",
                "data": {
                    "type": "output",
                    "id": "output_node_1"
                }
            }
        ]
    }
    mock_get_version.return_value = mock_version

    mock_sub_flow = MagicMock()
    
    run_count = 0
    def mock_run_side_effect(*args, **kwargs):
        nonlocal run_count
        run_count += 1
        if run_count == 1:
            return (WorkflowStatus.INPUT.value, "Waiting for user input")
        else:
            return (WorkflowStatus.SUCCESS.value, "Success")

    mock_sub_flow.run.side_effect = mock_run_side_effect
    
    mock_state = MagicMock()
    mock_state.next = ["input_node_idx"]
    mock_sub_flow.graph_engine.graph.get_state.return_value = mock_state
    
    mock_input_node = MagicMock()
    mock_input_node.type = "input"
    mock_input_node.is_dialog_input.return_value = True
    mock_sub_flow.graph_engine.nodes_map = {"input_node_idx": mock_input_node}
    
    mock_sub_flow.graph_engine.graph_state.get_variable.side_effect = lambda node_id, var_name: "自动推进成功结果" if node_id == "output_node_1" and var_name == "message" else None
    mock_workflow_class.return_value = mock_sub_flow

    node = create_mock_node(
        sub_flow_id="wf_child_input_wait",
        sub_flow_params=[{"key": "user_input", "value": "自动录入的提问"}]
    )
    result = node._run("exec_wait")
    
    assert result == {"output": "自动推进成功结果"}
    assert run_count == 2
    mock_sub_flow.run.assert_called_with({"input_node_idx": {"user_input": "自动录入的提问"}})

@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_required_param_empty_error(mock_get_version, mock_get_flow):
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    mock_version = MagicMock()
    mock_version.name = "required_form_workflow"
    mock_version.data = {
        "nodes": [
            {
                "id": "input_node_form",
                "type": "input",
                "data": {
                    "type": "input",
                    "tab": {"value": "form_input"},
                    "group_params": [
                        {
                            "params": [
                                {
                                    "key": "form_input",
                                    "value": [
                                        {"key": "name", "type": "text", "required": True, "value": "", "default_value": ""},
                                        {"key": "remark", "type": "text", "required": False, "value": "", "default_value": ""}
                                    ]
                                }
                            ]
                        }
                    ]
                }
            }
        ]
    }
    mock_get_version.return_value = mock_version

    node = create_mock_node(
        sub_flow_id="wf_child_required",
        sub_flow_params=[{"key": "name", "type": "input", "value": ""}]
    )

    with pytest.raises(Exception) as exc_info:
        node._run("exec_required_error")
    assert "name" in str(exc_info.value)
    assert "必填参数" in str(exc_info.value)
    mock_workflow_class.assert_not_called()


@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_optional_param_empty_allowed(mock_get_version, mock_get_flow):
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    mock_version = MagicMock()
    mock_version.name = "optional_form_workflow"
    mock_version.data = {
        "nodes": [
            {
                "id": "input_node_form",
                "type": "input",
                "data": {
                    "type": "input",
                    "tab": {"value": "form_input"},
                    "group_params": [
                        {
                            "params": [
                                {
                                    "key": "form_input",
                                    "value": [
                                        {"key": "remark", "type": "text", "required": False, "value": "", "default_value": ""}
                                    ]
                                }
                            ]
                        }
                    ]
                }
            },
            {
                "id": "output_node_1",
                "type": "output",
                "data": {"type": "output", "id": "output_node_1"}
            }
        ]
    }
    mock_get_version.return_value = mock_version

    mock_sub_flow = MagicMock()
    mock_sub_flow.run.return_value = (WorkflowStatus.SUCCESS.value, "Success")
    mock_sub_flow.graph_engine.graph_state.get_variable.return_value = "optional_ok"
    mock_workflow_class.return_value = mock_sub_flow

    node = create_mock_node(
        sub_flow_id="wf_child_optional",
        sub_flow_params=[{"key": "remark", "type": "input", "value": ""}]
    )

    result = node._run("exec_optional")
    assert result == {"output": "optional_ok"}


@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_missing_subflow_model_config_error(mock_get_version, mock_get_flow):
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    mock_version = MagicMock()
    mock_version.name = "missing_model_workflow"
    mock_version.data = {
        "nodes": [
            {
                "id": "llm_node_1",
                "type": "llm",
                "data": {
                    "id": "llm_node_1",
                    "type": "llm",
                    "name": "总结模型",
                    "group_params": [
                        {
                            "params": [
                                {"key": "model_id", "value": None}
                            ]
                        }
                    ]
                }
            }
        ]
    }
    mock_get_version.return_value = mock_version

    node = create_mock_node(sub_flow_id="wf_child_missing_model", sub_flow_params=[])

    with pytest.raises(Exception) as exc_info:
        node._run("exec_missing_model")
    assert "子工作流模型未配置" in str(exc_info.value)
    assert "总结模型" in str(exc_info.value)
    mock_workflow_class.assert_not_called()

@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_file_param_invalid_string_error(mock_get_version, mock_get_flow):
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    mock_version = MagicMock()
    mock_version.name = "file_input_workflow"
    mock_version.data = {
        "nodes": [
            {
                "id": "input_node_form",
                "type": "input",
                "data": {
                    "type": "input",
                    "tab": {"value": "form_input"},
                    "group_params": [
                        {
                            "params": [
                                {
                                    "key": "form_input",
                                    "value": [
                                        {"key": "homework_file", "type": "file", "required": True, "value": []}
                                    ]
                                }
                            ]
                        }
                    ]
                }
            }
        ]
    }
    mock_get_version.return_value = mock_version

    node = create_mock_node(
        sub_flow_id="wf_child_file",
        sub_flow_params=[{"key": "homework_file", "type": "input", "input_type": "file", "value": "["}]
    )

    with pytest.raises(Exception) as exc_info:
        node._run("exec_file_invalid")
    assert "homework_file" in str(exc_info.value)
    assert "JSON" in str(exc_info.value)
    assert "解析文件内容" in str(exc_info.value)
    assert "文件路径变量名称" in str(exc_info.value)
    mock_workflow_class.assert_not_called()


@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_file_param_ref_to_text_error(mock_get_version, mock_get_flow):
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    mock_version = MagicMock()
    mock_version.name = "file_input_workflow"
    mock_version.data = {
        "nodes": [
            {
                "id": "input_node_form",
                "type": "input",
                "data": {
                    "type": "input",
                    "tab": {"value": "form_input"},
                    "group_params": [
                        {
                            "params": [
                                {
                                    "key": "form_input",
                                    "value": [
                                        {"key": "homework_file", "type": "file", "required": True, "value": []}
                                    ]
                                }
                            ]
                        }
                    ]
                }
            }
        ]
    }
    mock_get_version.return_value = mock_version

    node = create_mock_node(
        sub_flow_id="wf_child_file",
        sub_flow_params=[{
            "key": "homework_file",
            "type": "ref",
            "input_type": "file",
            "value": "parent_input.file_content"
        }]
    )
    node.get_other_node_variable = MagicMock(return_value="[file content begin]\nexcel text\n[file content end]")

    with pytest.raises(Exception) as exc_info:
        node._run("exec_file_ref_text")
    assert "homework_file" in str(exc_info.value)
    assert "JSON" in str(exc_info.value)
    assert "解析文件内容" in str(exc_info.value)
    assert "文件路径变量名称" in str(exc_info.value)
    mock_workflow_class.assert_not_called()


@patch('bisheng.database.models.flow.FlowDao.get_flow_by_id')
@patch('bisheng.workflow.nodes.workflow_call.workflow_call.FlowVersionDao.get_version_by_flow')
def test_workflow_call_file_param_json_array_allowed(mock_get_version, mock_get_flow):
    mock_flow = MagicMock()
    mock_flow.user_id = 123
    mock_flow.flow_type = 10
    mock_get_flow.return_value = mock_flow

    mock_version = MagicMock()
    mock_version.name = "file_input_workflow"
    mock_version.data = {
        "nodes": [
            {
                "id": "input_node_form",
                "type": "input",
                "data": {
                    "type": "input",
                    "tab": {"value": "form_input"},
                    "group_params": [
                        {
                            "params": [
                                {
                                    "key": "form_input",
                                    "value": [
                                        {"key": "homework_file", "type": "file", "required": True, "value": []}
                                    ]
                                }
                            ]
                        }
                    ]
                }
            },
            {
                "id": "output_node_1",
                "type": "output",
                "data": {"type": "output", "id": "output_node_1"}
            }
        ]
    }
    mock_get_version.return_value = mock_version

    mock_sub_flow = MagicMock()
    mock_sub_flow.run.return_value = (WorkflowStatus.SUCCESS.value, "Success")
    mock_sub_flow.graph_engine.graph_state.get_variable.return_value = "file_ok"
    mock_workflow_class.return_value = mock_sub_flow

    node = create_mock_node(
        sub_flow_id="wf_child_file",
        sub_flow_params=[{
            "key": "homework_file",
            "type": "input",
            "input_type": "file",
            "value": '["/tmp/homework.pdf"]'
        }]
    )

    result = node._run("exec_file_valid")
    assert result == {"output": "file_ok"}
    called_workflow_data = mock_workflow_class.call_args[1].get("workflow_data")
    form_input = called_workflow_data["nodes"][0]["data"]["group_params"][0]["params"][0]["value"][0]
    assert form_input["value"] == ["/tmp/homework.pdf"]
