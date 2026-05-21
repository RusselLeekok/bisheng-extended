import pytest
import base64
import json
import os
from unittest.mock import MagicMock, patch, mock_open
from bisheng.workflow.common.node import BaseNodeData
from bisheng.workflow.nodes.custom_api_tool.custom_api_tool import CustomApiToolNode


def create_mock_node(http_config):
    node_data = BaseNodeData(
        id="custom_api_tool_test",
        type="custom_api_tool",
        name="测试自定义 API 工具",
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
    node.node_params = {
        "http_config": http_config
    }
    # Mock 父类或自身方法，避免外部依赖
    node.get_other_node_variable = MagicMock(side_effect=lambda x: f"ref_of_{x}")
    node.parse_template_msg = MagicMock(side_effect=lambda x: x.replace("{{var}}", "parsed_var"))
    return node


def test_parse_single_param():
    node = create_mock_node({})
    
    # 1. 引用类型
    k, v = node.parse_single_param({"key": "param1", "type": "ref", "value": "node_x.var_y"})
    assert k == "param1"
    assert v == "ref_of_node_x.var_y"
    
    # 2. 字符串类型，带变量模板
    k, v = node.parse_single_param({"key": "param2", "type": "input", "value": "val_{{var}}"})
    assert k == "param2"
    assert v == "val_parsed_var"
    
    # 3. 非字符串类型
    k, v = node.parse_single_param({"key": "param3", "type": "input", "value": 123})
    assert k == "param3"
    assert v == 123
    
    # 4. key 为空
    k, v = node.parse_single_param({"key": "", "type": "input", "value": "val"})
    assert k is None
    assert v is None


@patch('requests.request')
def test_run_success_get(mock_request):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"code": 200, "data": "hello"}
    mock_request.return_value = mock_resp
    
    http_config = {
        "method": "GET",
        "url": "http://example.com/api",
        "headers": [{"key": "X-Test", "type": "input", "value": "test_header"}],
        "params": [{"key": "q", "type": "input", "value": "test_query"}],
        "ssl_verify": False,
        "timeout": 30,
        "retry_on_failure": False
    }
    
    node = create_mock_node(http_config)
    result = node._run("exec_123")
    
    assert result == {"output": {"code": 200, "data": "hello"}}
    mock_request.assert_called_once_with(
        method="GET",
        url="http://example.com/api",
        headers={"X-Test": "test_header"},
        params={"q": "test_query"},
        verify=False,
        timeout=30
    )


@patch('requests.request')
def test_run_auth_bearer(mock_request):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {}
    mock_request.return_value = mock_resp
    
    # Bearer 鉴权
    http_config = {
        "method": "GET",
        "url": "http://example.com",
        "auth": {
            "type": "bearer",
            "api_key": "my_secret_token"
        }
    }
    node = create_mock_node(http_config)
    node._run("exec_123")
    
    called_kwargs = mock_request.call_args[1]
    assert called_kwargs["headers"]["Authorization"] == "Bearer my_secret_token"


@patch('requests.request')
def test_run_auth_basic(mock_request):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {}
    mock_request.return_value = mock_resp
    
    # Basic 鉴权
    http_config = {
        "method": "GET",
        "url": "http://example.com",
        "auth": {
            "type": "basic",
            "api_key": "user:pass"
        }
    }
    node = create_mock_node(http_config)
    node._run("exec_123")
    
    called_kwargs = mock_request.call_args[1]
    expected_basic = base64.b64encode("user:pass".encode('utf-8')).decode('utf-8')
    assert called_kwargs["headers"]["Authorization"] == f"Basic {expected_basic}"


@patch('requests.request')
def test_run_auth_custom(mock_request):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {}
    mock_request.return_value = mock_resp
    
    # Custom Header 鉴权
    http_config = {
        "method": "GET",
        "url": "http://example.com",
        "auth": {
            "type": "custom",
            "api_key": "custom_val",
            "api_location": "header",
            "parameter_name": "X-Custom-Key"
        }
    }
    node = create_mock_node(http_config)
    node._run("exec_123")
    assert mock_request.call_args[1]["headers"]["X-Custom-Key"] == "custom_val"
    
    # Custom Query 鉴权
    http_config["auth"]["api_location"] = "query"
    node = create_mock_node(http_config)
    node._run("exec_123")
    assert mock_request.call_args[1]["params"]["X-Custom-Key"] == "custom_val"


@patch('requests.request')
def test_run_body_json_valid(mock_request):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {}
    mock_request.return_value = mock_resp
    
    # 合法的 JSON body
    http_config = {
        "method": "POST",
        "url": "http://example.com",
        "body_type": "JSON",
        "body_json": '{"a": 1, "b": "{{var}}"}'
    }
    node = create_mock_node(http_config)
    node._run("exec_123")
    
    called_kwargs = mock_request.call_args[1]
    assert called_kwargs["json"] == {"a": 1, "b": "parsed_var"}


@patch('requests.request')
def test_run_body_json_invalid(mock_request):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {}
    mock_request.return_value = mock_resp
    
    # 非法 JSON 降级发送原始数据
    http_config = {
        "method": "POST",
        "url": "http://example.com",
        "body_type": "JSON",
        "body_json": 'not a valid json string'
    }
    node = create_mock_node(http_config)
    node._run("exec_123")
    
    called_kwargs = mock_request.call_args[1]
    assert called_kwargs["data"] == "not a valid json string"
    assert called_kwargs["headers"]["Content-Type"] == "application/json"


@patch('requests.request')
def test_run_body_raw(mock_request):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {}
    mock_request.return_value = mock_resp
    
    http_config = {
        "method": "POST",
        "url": "http://example.com",
        "body_type": "raw",
        "body_raw": "raw content {{var}}"
    }
    node = create_mock_node(http_config)
    node._run("exec_123")
    
    called_kwargs = mock_request.call_args[1]
    assert called_kwargs["data"] == "raw content parsed_var"


@patch('requests.request')
def test_run_body_form_data(mock_request):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {}
    mock_request.return_value = mock_resp
    
    http_config = {
        "method": "POST",
        "url": "http://example.com",
        "body_type": "form-data",
        "body_form_data": [
            {"key": "user", "type": "input", "value": "alice"},
            {"key": "file_ref", "type": "ref", "value": "node_1.file"}
        ]
    }
    node = create_mock_node(http_config)
    node._run("exec_123")
    
    called_kwargs = mock_request.call_args[1]
    # form-data 应该以 multipart/form-data 里的 files 传递，格式如 {key: (None, value)}
    assert called_kwargs["files"] == {
        "user": (None, "alice"),
        "file_ref": (None, "ref_of_node_1.file")
    }


@patch('requests.request')
def test_run_body_urlencoded(mock_request):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {}
    mock_request.return_value = mock_resp
    
    http_config = {
        "method": "POST",
        "url": "http://example.com",
        "body_type": "x-www-form-urlencoded",
        "body_urlencoded": [
            {"key": "name", "type": "input", "value": "bob"},
            {"key": "age", "type": "input", "value": "20"}
        ]
    }
    node = create_mock_node(http_config)
    node._run("exec_123")
    
    called_kwargs = mock_request.call_args[1]
    assert called_kwargs["data"] == {"name": "bob", "age": "20"}


@patch('requests.request')
@patch('os.path.exists')
def test_run_body_binary(mock_exists, mock_request):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {}
    mock_request.return_value = mock_resp
    
    # 路径不存在
    mock_exists.return_value = False
    http_config = {
        "method": "POST",
        "url": "http://example.com",
        "body_type": "binary",
        "body_binary": "/path/to/nonexistent/file.bin"
    }
    node = create_mock_node(http_config)
    node._run("exec_123")
    assert mock_request.call_args[1]["data"] == "/path/to/nonexistent/file.bin"
    
    # 路径存在
    mock_exists.return_value = True
    fake_file = MagicMock()
    with patch('builtins.open', mock_open(read_data=b"file_bytes")) as mock_file:
        node._run("exec_123")
        called_kwargs = mock_request.call_args[1]
        # data 应为文件句柄
        assert called_kwargs["data"] is not None
        mock_file.assert_called_once_with("/path/to/nonexistent/file.bin", "rb")


@patch('requests.request')
@patch('time.sleep')
def test_run_retry_success(mock_sleep, mock_request):
    # 模拟前两次请求均抛出异常，第三次请求成功返回 200
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"ok": True}
    
    mock_request.side_effect = [
        Exception("Conn failure 1"),
        Exception("Conn failure 2"),
        mock_resp
    ]
    
    http_config = {
        "method": "GET",
        "url": "http://example.com",
        "retry_on_failure": True,
        "max_retries": 3,
        "retry_interval": 500  # 500 毫秒 -> 0.5 秒
    }
    node = create_mock_node(http_config)
    result = node._run("exec_123")
    
    assert result == {"output": {"ok": True}}
    assert mock_request.call_count == 3
    # 验证 sleep 被调用了 2 次，间隔为 0.5s
    assert mock_sleep.call_count == 2
    mock_sleep.assert_any_call(0.5)


@patch('requests.request')
@patch('time.sleep')
def test_run_retry_http_error_trigger(mock_sleep, mock_request):
    # 模拟状态码为 500，应当触发重试
    mock_resp_500 = MagicMock()
    mock_resp_500.status_code = 500
    mock_resp_500.text = "Internal error"
    
    mock_resp_200 = MagicMock()
    mock_resp_200.status_code = 200
    mock_resp_200.json.return_value = {"ok": True}
    
    mock_request.side_effect = [mock_resp_500, mock_resp_200]
    
    http_config = {
        "method": "GET",
        "url": "http://example.com",
        "retry_on_failure": True,
        "max_retries": 2,
        "retry_interval": 100
    }
    node = create_mock_node(http_config)
    result = node._run("exec_123")
    
    assert result == {"output": {"ok": True}}
    assert mock_request.call_count == 2


@patch('requests.request')
@patch('time.sleep')
def test_run_error_handling_ignore_connection_fail(mock_sleep, mock_request):
    # 模拟网络失败且没有返回对象 (resp is None)
    mock_request.side_effect = Exception("Fatal connection failure")
    
    # 忽略异常
    http_config = {
        "method": "GET",
        "url": "http://example.com",
        "retry_on_failure": False,
        "error_handling": "ignore"
    }
    node = create_mock_node(http_config)
    result = node._run("exec_123")
    
    assert result["output"]["success"] is False
    assert "HTTP 请求失败且重试耗尽" in result["output"]["error"]


@patch('requests.request')
@patch('time.sleep')
def test_run_error_handling_raise_connection_fail(mock_sleep, mock_request):
    mock_request.side_effect = Exception("Fatal connection failure")
    
    # 不忽略异常 (error_handling 设为 "none")
    http_config = {
        "method": "GET",
        "url": "http://example.com",
        "retry_on_failure": False,
        "error_handling": "none"
    }
    node = create_mock_node(http_config)
    
    with pytest.raises(Exception) as exc_info:
        node._run("exec_123")
    assert "HTTP 请求失败且重试耗尽" in str(exc_info.value)


@patch('requests.request')
@patch('time.sleep')
def test_run_error_handling_ignore_http_error(mock_sleep, mock_request):
    # 模拟返回 500 且忽略异常
    mock_resp = MagicMock()
    mock_resp.status_code = 500
    mock_resp.json.side_effect = ValueError()
    mock_resp.text = "internal error body"
    mock_request.return_value = mock_resp
    
    http_config = {
        "method": "GET",
        "url": "http://example.com",
        "retry_on_failure": False,
        "error_handling": "ignore"
    }
    node = create_mock_node(http_config)
    result = node._run("exec_123")
    # 忽略异常时，应原样返回错误响应的 text (如果非 json)
    assert result == {"output": "internal error body"}


@patch('requests.request')
@patch('time.sleep')
def test_run_error_handling_raise_http_error(mock_sleep, mock_request):
    # 模拟返回 500 且抛出异常
    mock_resp = MagicMock()
    mock_resp.status_code = 500
    mock_resp.text = "internal error body"
    mock_request.return_value = mock_resp
    
    http_config = {
        "method": "GET",
        "url": "http://example.com",
        "retry_on_failure": False,
        "error_handling": "none"
    }
    node = create_mock_node(http_config)
    
    with pytest.raises(Exception) as exc_info:
        node._run("exec_123")
    assert "HTTP 请求返回错误状态码 500" in str(exc_info.value)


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
