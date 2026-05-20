import pytest
from unittest.mock import MagicMock, patch
from bisheng.workflow.common.node import BaseNodeData
from bisheng.workflow.nodes.custom_api_tool.custom_api_tool import CustomApiToolNode


def test_parse_custom_params():
    """
    测试参数解析，确保正确处理引用类型(ref)和直接输入中的模板文本。
    """
    # 构造模拟的节点数据
    node_data = BaseNodeData(
        id="custom_api_tool_test",
        type="custom_api_tool",
        name="测试自定义 API 工具",
        group_params=[]
    )
    
    # 实例化节点
    node = CustomApiToolNode(
        node_data=node_data,
        workflow_id="wf_123",
        user_id=123,
        graph_state=MagicMock(),
        target_edges=[],
        max_steps=10,
        callback=MagicMock(),
        workflow_name="测试工作流"
    )
    
    # 模拟 BaseNode 中获取外部变量与解析模板的方法
    node.get_other_node_variable = MagicMock(return_value="ref_value")
    node.parse_template_msg = MagicMock(return_value="template_parsed_value")
    
    raw_params = [
        {"key": "param1", "type": "ref", "value": "start_node.var1"},
        {"key": "param2", "type": "input", "value": "hello {{#start_node.var1#}}"},
        {"key": "param3", "type": "input", "value": 123}  # 非字符串输入
    ]
    
    parsed = node.parse_custom_params(raw_params)
    
    # 验证引用变量被正确解析
    assert parsed["param1"] == "ref_value"
    node.get_other_node_variable.assert_called_once_with("start_node.var1")
    
    # 验证模板文本被正确解析
    assert parsed["param2"] == "template_parsed_value"
    node.parse_template_msg.assert_called_once_with("hello {{#start_node.var1#}}")
    
    # 验证非字符串输入被原样保留
    assert parsed["param3"] == 123


@patch('bisheng.workflow.nodes.custom_api_tool.custom_api_tool.OpenApiTools')
def test_custom_api_tool_form_run(mock_openapi_tools):
    """
    测试可视化表单模式 (form) 下请求参数推导及接口调用的完整流程。
    """
    # 构造模拟的节点数据与参数
    node_data = BaseNodeData(
        id="custom_api_tool_test",
        type="custom_api_tool",
        name="测试自定义 API 工具",
        tab={"value": "form"},
        group_params=[]
    )
    
    node = CustomApiToolNode(
        node_data=node_data,
        workflow_id="wf_123",
        user_id=123,
        graph_state=MagicMock(),
        target_edges=[],
        max_steps=10,
        callback=MagicMock(),
        workflow_name="测试工作流"
    )
    
    # 设置节点参数
    node.node_params = {
        "server_host": "https://httpbin.org",
        "method": "POST",
        "path": "/post/{id}",
        "api_params": [
            {"key": "id", "type": "input", "value": "100"},
            {"key": "name", "type": "input", "value": "bisheng"}
        ],
        "auth_method": 0
    }
    
    # 模拟工具返回 JSON 字符串响应
    mock_tool_instance = MagicMock()
    mock_tool_instance.run.return_value = '{"success": true, "code": 200}'
    mock_openapi_tools.get_api_tool.return_value = mock_tool_instance
    
    result = node._run("exec_123")
    
    # 验证返回的数据被自动反序列化
    assert result == {"output": {"success": True, "code": 200}}
    
    # 验证 get_api_tool 被以预期的参数调用
    mock_openapi_tools.get_api_tool.assert_called_once()
    called_args, called_kwargs = mock_openapi_tools.get_api_tool.call_args
    
    assert called_kwargs["url"] == "https://httpbin.org"
    extra = called_kwargs["params"]
    assert extra["path"] == "/post/{id}"
    assert extra["method"] == "post"
    
    # 验证自动识别的参数类型
    parameters = extra["parameters"]
    id_param = next(p for p in parameters if p["name"] == "id")
    name_param = next(p for p in parameters if p["name"] == "name")
    
    assert id_param["in"] == "path"   # 路径参数
    assert name_param["in"] == "body"  # POST 请求，默认非路径参数为 body


@patch('bisheng.workflow.nodes.custom_api_tool.custom_api_tool.OpenApiTools')
def test_custom_api_tool_schema_run(mock_openapi_tools):
    """
    测试 OpenAPI Schema 导入模式下的接口运行流程。
    """
    node_data = BaseNodeData(
        id="custom_api_tool_test",
        type="custom_api_tool",
        name="测试自定义 API 工具",
        tab={"value": "schema"},
        group_params=[]
    )
    
    node = CustomApiToolNode(
        node_data=node_data,
        workflow_id="wf_123",
        user_id=123,
        graph_state=MagicMock(),
        target_edges=[],
        max_steps=10,
        callback=MagicMock(),
        workflow_name="测试工作流"
    )
    
    # 标准 OpenAPI Schema 内容
    schema_yaml = """
openapi: 3.0.0
info:
  title: Test API
  version: 1.0.0
servers:
  - url: https://api.example.com
paths:
  /users:
    get:
      operationId: listUsers
      responses:
        '200':
          description: OK
"""
    
    node.node_params = {
        "openapi_schema": schema_yaml,
        "operation_id": "listUsers",
        "api_params": [],
        "auth_method": 0
    }
    
    mock_tool_instance = MagicMock()
    mock_tool_instance.run.return_value = "plain response text"
    mock_openapi_tools.get_api_tool.return_value = mock_tool_instance
    
    result = node._run("exec_123")
    
    # 验证非 JSON 响应能够退化并原样输出
    assert result == {"output": "plain response text"}


def test_base_node_data_robust_validation():
    """
    测试 BaseNodeData 的强健性校验逻辑，确保历史包含 boolean 类型 help/label 的数据也能成功序列化为字符串。
    """
    raw_data = {
        "id": "custom_api_tool_test",
        "type": "custom_api_tool",
        "name": "测试自定义 API 工具",
        "group_params": [
            {
                "name": "基础设置",
                "params": [
                    {
                        "key": "server_host",
                        "label": True,          # 布尔类型 label
                        "type": "input",
                        "placeholder": "test_placeholder",
                        "required": True,
                        "help": True,           # 布尔类型 help
                        "value": "https://catfact.ninja"
                    }
                ]
            }
        ]
    }
    
    # 验证能够顺利被 Pydantic 实例化而不会抛出 ValidationError
    node_data = BaseNodeData(**raw_data)
    
    # 校验布尔类型是否已被自动转换为字符串
    param = node_data.group_params[0].params[0]
    assert param.label == "true"
    assert param.help == "true"

