from typing import Optional, Dict, List, Literal

from pydantic import BaseModel, Field, field_validator

from bisheng.tool.domain.const import AuthMethod, AuthType


class TestToolReq(BaseModel):
    server_host: str = Field(default='', description='Root address of the service')
    openapi_schema: Optional[str] = Field(default='', description='openapi schema')
    extra: str = Field(default='', description='Api After the object is parsedextraData field')
    auth_method: int = Field(default=AuthMethod.NO.value, description='Certification Type')
    auth_type: Optional[str] = Field(default=AuthType.BASIC.value, description='Auth Type')
    api_key: Optional[str] = Field(default='', description='api key')
    api_location: Optional[str] = Field(default='', description='api location')
    parameter_name: Optional[str] = Field(default='', description='parameter_name')

    request_params: Dict = Field(default=None, description='User Filled Request Parameters')


class OpenApiToolParam(BaseModel):
    label: Optional[str] = Field(default='', description='Display name')
    name: str = Field(default='', description='Parameter name')
    in_: Literal['query', 'path', 'body'] = Field(default='query', alias='in', description='Parameter position')
    type: Literal['string', 'integer', 'number', 'boolean', 'object', 'array'] = Field(
        default='string',
        description='Parameter type'
    )
    required: bool = Field(default=False, description='Whether the parameter is required')
    description: Optional[str] = Field(default='', description='Parameter description')

    @field_validator('name')
    @classmethod
    def validate_name(cls, value: str):
        if not value or not value.strip():
            raise ValueError('parameter name is required')
        return value.strip()


class OpenApiToolPreviewReq(BaseModel):
    tool_name: str = Field(default='', description='Tool category name')
    tool_code: str = Field(default='', description='Operation id')
    description: Optional[str] = Field(default='', description='Tool description')
    method: Literal['get', 'post', 'put', 'delete'] = Field(default='get', description='HTTP method')
    server_host: str = Field(default='', description='Server host')
    path: str = Field(default='', description='API path')
    auth_method: int = Field(default=AuthMethod.NO.value, description='Certification Type')
    auth_type: Optional[str] = Field(default=AuthType.BASIC.value, description='Auth Type')
    api_location: Optional[Literal['header', 'query']] = Field(default='query', description='API key location')
    parameter_name: Optional[str] = Field(default='', description='API key parameter name')
    request_params: List[OpenApiToolParam] = Field(default_factory=list, description='Request parameters')
    response_params: List[OpenApiToolParam] = Field(default_factory=list, description='Response parameters')

    @field_validator('tool_name', 'tool_code', 'server_host', 'path')
    @classmethod
    def validate_required_string(cls, value: str):
        if not value or not value.strip():
            raise ValueError('required field is empty')
        return value.strip()
