import json
import re
import os
import time
import base64
import requests
from typing import Dict, Any, List

from bisheng.workflow.nodes.base import BaseNode
from bisheng.workflow.common.node import BaseNodeData


class CustomApiToolNode(BaseNode):
    """
    工作流 HTTP 请求节点（取代原自定义 API 工具节点）。
    支持类似 Postman 的全面 HTTP 配置，包含 Method/URL、Headers/Params 列表、
    Body（支持多种数据格式）、SSL 验证开关、超时数值、失败重试及异常处理。
    """

    def parse_single_param(self, param: dict) -> tuple:
        """
        解析单条键值对参数，将其中的变量引用或模板字符串转换为真实值。
        """
        k = param.get('key')
        t = param.get('type')
        v = param.get('value')
        if not k:
            return None, None
        
        if t == 'ref' and v:
            return k, self.get_other_node_variable(v)
        elif v is not None:
            if isinstance(v, str):
                return k, self.parse_template_msg(v)
            else:
                return k, v
        return k, ""

    def parse_template_msg(self, msg: str) -> str:
        """
        解析并替换模板信息中的变量引用。
        """
        if not isinstance(msg, str):
            return msg
        msg_template, variables = self.parse_msg_with_variables(msg)
        return msg_template

    def _run(self, unique_id: str) -> Dict[str, Any]:
        # 1. 提取核心的 http_config 大参数
        http_config = self.node_params.get('http_config', {})
        if not http_config:
            raise Exception("未找到有效的 HTTP 请求节点配置 (http_config)")

        method = http_config.get('method', 'POST').upper()
        url = http_config.get('url', '')
        headers_raw = http_config.get('headers', [])
        params_raw = http_config.get('params', [])
        body_type = http_config.get('body_type', 'none')
        ssl_verify = http_config.get('ssl_verify', True)
        timeout = http_config.get('timeout', 60)
        retry_on_failure = http_config.get('retry_on_failure', True)
        max_retries = http_config.get('max_retries', 3)
        retry_interval = http_config.get('retry_interval', 100) / 1000.0  # 毫秒转秒
        error_handling = http_config.get('error_handling', 'none')
        auth = http_config.get('auth', {})

        # 2. 动态解析变量和占位符
        url = self.parse_template_msg(url)

        headers = {}
        for h in headers_raw:
            k, v = self.parse_single_param(h)
            if k:
                headers[k] = str(v)

        params = {}
        for p in params_raw:
            k, v = self.parse_single_param(p)
            if k:
                params[k] = str(v)

        # 3. 注入鉴权配置
        if auth and auth.get('type') != 'none':
            auth_type = auth.get('type')
            api_key = auth.get('api_key', '')
            
            # 解析鉴权变量
            api_key_parsed = self.parse_template_msg(api_key)
            
            if auth_type == 'bearer':
                headers['Authorization'] = f"Bearer {api_key_parsed}"
            elif auth_type == 'basic':
                auth_bytes = base64.b64encode(api_key_parsed.encode('utf-8')).decode('utf-8')
                headers['Authorization'] = f"Basic {auth_bytes}"
            elif auth_type == 'custom':
                api_location = auth.get('api_location', 'header')
                parameter_name = auth.get('parameter_name', 'Authorization')
                if parameter_name:
                    if api_location == 'header':
                        headers[parameter_name] = api_key_parsed
                    else:
                        params[parameter_name] = api_key_parsed

        # 4. 构建 Body 参数
        req_data = None
        req_json = None
        req_files = None

        if body_type == 'JSON':
            body_json_raw = http_config.get('body_json', '')
            body_json_parsed = self.parse_template_msg(body_json_raw)
            try:
                # 尝试转化为 json 对象发送
                req_json = json.loads(body_json_parsed)
            except Exception:
                # 转化失败则按原始字符串发送
                req_data = body_json_parsed
                if 'Content-Type' not in headers:
                    headers['Content-Type'] = 'application/json'
        elif body_type == 'raw':
            body_raw = http_config.get('body_raw', '')
            req_data = self.parse_template_msg(body_raw)
        elif body_type == 'form-data':
            form_data = {}
            for item in http_config.get('body_form_data', []):
                k, v = self.parse_single_param(item)
                if k:
                    form_data[k] = str(v)
            # 使用 files 以便 requests 库自动以 multipart/form-data 格式发送
            req_files = {k: (None, v) for k, v in form_data.items()}
        elif body_type == 'x-www-form-urlencoded':
            urlencoded_data = {}
            for item in http_config.get('body_urlencoded', []):
                k, v = self.parse_single_param(item)
                if k:
                    urlencoded_data[k] = str(v)
            req_data = urlencoded_data
        elif body_type == 'binary':
            body_binary = http_config.get('body_binary', '')
            binary_val = self.parse_template_msg(body_binary)
            if isinstance(binary_val, str) and os.path.exists(binary_val):
                req_data = open(binary_val, 'rb')
            else:
                req_data = binary_val

        # 5. 发起网络请求与重试控制循环
        attempt = 0
        resp = None
        last_exception = None

        while attempt <= (max_retries if retry_on_failure else 0):
            try:
                req_kwargs = {
                    "method": method,
                    "url": url,
                    "headers": headers,
                    "params": params,
                    "verify": ssl_verify,
                    "timeout": timeout
                }

                if req_json is not None:
                    req_kwargs["json"] = req_json
                if req_data is not None:
                    req_kwargs["data"] = req_data
                if req_files is not None:
                    req_kwargs["files"] = req_files

                resp = requests.request(**req_kwargs)
                
                # 若状态码为错误码，视作请求失败触发重试
                if resp.status_code >= 400:
                    raise requests.exceptions.HTTPError(
                        f"HTTP 状态码错误: {resp.status_code}", response=resp
                    )
                
                break  # 成功，跳出循环
            except Exception as e:
                last_exception = e
                # 如果打开了 binary 且是文件流，重试前需要重置或重新打开
                if body_type == 'binary' and hasattr(req_data, 'seek'):
                    try:
                        req_data.seek(0)
                    except Exception:
                        pass
                
                attempt += 1
                if attempt <= (max_retries if retry_on_failure else 0):
                    time.sleep(retry_interval)
                else:
                    break

        # 6. 解析并处理返回数据，包含静默忽略异常
        if resp is None:
            # 说明循环结束均失败
            if error_handling == 'ignore':
                return {
                    "output": {
                        "success": False,
                        "error": f"HTTP 请求失败且重试耗尽: {str(last_exception)}"
                    }
                }
            else:
                raise Exception(f"HTTP 请求失败且重试耗尽: {str(last_exception)}")

        # 尝试反序列化返回的内容
        try:
            output_json = resp.json()
        except Exception:
            output_json = resp.text

        # 如果返回的是错误状态码，但没抛出异常（如请求没抛异常，但状态码>=400）
        if resp.status_code >= 400:
            if error_handling == 'ignore':
                return {
                    "output": output_json
                }
            else:
                raise Exception(f"HTTP 请求返回错误状态码 {resp.status_code}: {resp.text}")

        return {
            "output": output_json
        }

    def parse_log(self, unique_id: str, result: dict) -> Any:
        # 记录简版运行日志
        http_config = self.node_params.get('http_config', {})
        method = http_config.get('method', 'POST')
        url = http_config.get('url', '')
        
        ret = [
            {
                "key": "method",
                "value": method,
                "type": "params"
            },
            {
                "key": "url",
                "value": url,
                "type": "params"
            },
            {
                "key": "output",
                "value": result.get("output", ''),
                "type": "params"
            }
        ]
        return [ret]
