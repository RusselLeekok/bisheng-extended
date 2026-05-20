from bisheng.tool.domain.services.tool import ToolServices
from bisheng.tool.domain.schemas import OpenApiToolPreviewReq, OpenApiToolParam

def test_build_openapi_schema_auto_path_injection():
    """
    测试后端生成 OpenAPI Schema 时，是否能自动从路径中识别占位符参数并补全入参定义。
    """
    req = OpenApiToolPreviewReq(
        tool_name="Test Tool",
        tool_code="test_code",
        description="description",
        method="get",
        server_host="https://api.example.com",
        path="/users/{userId}/books/{bookId}",
        auth_method=0,
        auth_type="basic",
        api_location="query",
        parameter_name="",
        request_params=[
            # 故意不传入 path 类型的参数，测试补全功能
            OpenApiToolParam(
                label="q",
                name="q",
                in_="query",
                type="string",
                required=False,
                description="search query"
            )
        ],
        response_params=[]
    )

    schema = ToolServices.build_openapi_schema(req)
    
    # 验证路径正确构造
    assert "/users/{userId}/books/{bookId}" in schema["paths"]
    
    parameters = schema["paths"]["/users/{userId}/books/{bookId}"]["get"]["parameters"]
    
    # 验证包含了用户自定义入参，以及自动推导生成的路径参数
    assert len(parameters) == 3
    
    param_names = [p["name"] for p in parameters]
    assert "q" in param_names
    assert "userId" in param_names
    assert "bookId" in param_names

    userId_param = next(p for p in parameters if p["name"] == "userId")
    assert userId_param["in"] == "path"
    assert userId_param["required"] is True
    assert userId_param["schema"] == {"type": "string"}

    bookId_param = next(p for p in parameters if p["name"] == "bookId")
    assert bookId_param["in"] == "path"
    assert bookId_param["required"] is True
    assert bookId_param["schema"] == {"type": "string"}
