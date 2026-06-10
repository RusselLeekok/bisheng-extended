import re
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from typing import Any, Dict, Iterable

from bisheng.workflow.nodes.base import BaseNode
from bisheng.workflow.nodes.input.input import InputNode, ParseModeEnum


class FileParseNode(InputNode):
    """Parse uploaded file URLs into text content using the input node parser."""

    FILE_URL_PATTERN = re.compile(r'https?://\S+', re.IGNORECASE)
    DEFAULT_PARSE_CONFIG = {
        'timeout': 60,
        'retry_on_failure': True,
        'max_retries': 1,
        'retry_interval': 1000,
        'error_handling': 'none',
    }

    def __init__(self, *args, **kwargs):
        BaseNode.__init__(self, *args, **kwargs)
        self._image_ext = ['png', 'jpg', 'jpeg', 'bmp']
        self._vector_client = None
        self._es_client = None
        self.graph_state.set_variable_type_by_str(f'{self.id}.file_content', 'string')

    def _run(self, unique_id: str) -> Dict[str, Any]:
        file_urls = self._normalize_file_urls(self._resolve_file_url(self.node_params.get('file_url')))
        mineru_request_kwargs = self._get_mineru_request_kwargs()
        key_info = {
            'key': 'file_metadata',
            'file_content': 'file_content',
            'file_path': 'file_path',
            'image_file': 'image_file',
            'file_type': 'all',
            'file_parse_mode': ParseModeEnum.EXTRACT_TEXT,
            'file_content_size': self.node_params.get('file_content_size', 15000),
            'mineru_request_kwargs': mineru_request_kwargs,
            'raw_json_file_content': self._is_raw_json_return_format(mineru_request_kwargs.get('return_format')),
        }
        return self._parse_upload_file_with_retry('file_url', key_info, file_urls)

    def _parse_upload_file_with_retry(self, key: str, key_info: dict, file_urls: list[str]) -> Dict[str, Any]:
        parse_config = self._get_parse_config()
        retry_on_failure = parse_config['retry_on_failure']
        max_retries = parse_config['max_retries'] if retry_on_failure else 0
        retry_interval = parse_config['retry_interval'] / 1000.0
        last_exception = None

        for attempt in range(max_retries + 1):
            try:
                return self._parse_upload_file_with_timeout(
                    key,
                    key_info,
                    file_urls,
                    parse_config['timeout'],
                )
            except Exception as e:
                last_exception = e
                if attempt >= max_retries:
                    break
                time.sleep(retry_interval)

        if parse_config['error_handling'] == 'ignore':
            return self._empty_parse_result(key_info)
        raise last_exception

    @staticmethod
    def _empty_parse_result(key_info: dict) -> Dict[str, Any]:
        return {
            key_info['key']: [],
            key_info['file_content']: '',
            key_info['file_path']: [],
            key_info['image_file']: [],
        }

    def _parse_upload_file_with_timeout(
            self,
            key: str,
            key_info: dict,
            file_urls: list[str],
            timeout_seconds: int,
    ) -> Dict[str, Any]:
        if timeout_seconds <= 0:
            return self.parse_upload_file(key, key_info, file_urls)

        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(self.parse_upload_file, key, key_info, file_urls)
        try:
            return future.result(timeout=timeout_seconds)
        except TimeoutError as e:
            future.cancel()
            raise TimeoutError(f'文档解析超过超时时间 {timeout_seconds} 秒') from e
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _get_parse_config(self) -> dict:
        raw_config = self.node_params.get('parse_config') or {}
        config = {**self.DEFAULT_PARSE_CONFIG, **raw_config}

        config['timeout'] = self._normalize_positive_int(config.get('timeout'), self.DEFAULT_PARSE_CONFIG['timeout'])
        config['retry_on_failure'] = bool(config.get('retry_on_failure'))
        config['max_retries'] = self._normalize_non_negative_int(
            config.get('max_retries'), self.DEFAULT_PARSE_CONFIG['max_retries']
        )
        config['retry_interval'] = self._normalize_non_negative_int(
            config.get('retry_interval'), self.DEFAULT_PARSE_CONFIG['retry_interval']
        )
        config['error_handling'] = config.get('error_handling') or self.DEFAULT_PARSE_CONFIG['error_handling']
        return config

    def _get_mineru_request_kwargs(self) -> dict:
        parse_config = self._get_parse_config()
        request_kwargs = {}

        return_content_list = parse_config.get('return_content_list')
        if return_content_list != 'global' and return_content_list is not None:
            request_kwargs['return_content_list'] = self._normalize_bool(return_content_list)

        return_format = parse_config.get('return_format')
        if return_format and return_format != 'global':
            request_kwargs['return_format'] = return_format

        return request_kwargs

    @staticmethod
    def _is_raw_json_return_format(return_format: str | None) -> bool:
        return return_format in {'content_list', 'middle', 'middle_json'}

    @staticmethod
    def _normalize_bool(value: Any) -> bool:
        if isinstance(value, str):
            return value.lower() == 'true'
        return bool(value)

    @staticmethod
    def _normalize_positive_int(value: Any, default: int) -> int:
        try:
            value = int(value)
        except (TypeError, ValueError):
            return default
        return value if value > 0 else default

    @staticmethod
    def _normalize_non_negative_int(value: Any, default: int) -> int:
        try:
            value = int(value)
        except (TypeError, ValueError):
            return default
        return value if value >= 0 else default

    def _resolve_file_url(self, value: Any) -> Any:
        if not isinstance(value, str):
            return value

        value = value.strip()
        if not value:
            return []
        if self.FILE_URL_PATTERN.search(value):
            return value

        try:
            variable_value = self.get_other_node_variable(value)
        except Exception:
            variable_value = None
        return variable_value if variable_value is not None else value

    def _normalize_file_urls(self, value: Any) -> list[str]:
        if not value:
            return []
        if isinstance(value, str):
            value = value.strip()
            matched = self.FILE_URL_PATTERN.search(value)
            return [matched.group(0)] if matched else [value]
        if isinstance(value, dict):
            for key in ('url', 'file_url', 'file_path', 'path'):
                if value.get(key):
                    return self._normalize_file_urls(value[key])
            return []
        if isinstance(value, Iterable):
            ret = []
            for one in value:
                ret.extend(self._normalize_file_urls(one))
            return ret
        return []

    def parse_log(self, unique_id: str, result: dict) -> Any:
        return [[
            {'key': f'{self.id}.file_url', 'value': self.node_params.get('file_url'), 'type': 'variable'},
            {'key': f'{self.id}.file_content', 'value': result.get('file_content', ''), 'type': 'variable'},
        ]]
