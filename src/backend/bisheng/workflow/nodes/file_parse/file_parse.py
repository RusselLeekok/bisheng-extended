import re
from typing import Any, Dict, Iterable

from bisheng.workflow.nodes.base import BaseNode
from bisheng.workflow.nodes.input.input import InputNode, ParseModeEnum


class FileParseNode(InputNode):
    """Parse uploaded file URLs into text content using the input node parser."""

    FILE_URL_PATTERN = re.compile(r'https?://\S+', re.IGNORECASE)

    def __init__(self, *args, **kwargs):
        BaseNode.__init__(self, *args, **kwargs)
        self._image_ext = ['png', 'jpg', 'jpeg', 'bmp']
        self._vector_client = None
        self._es_client = None
        self.graph_state.set_variable_type_by_str(f'{self.id}.file_content', 'string')

    def _run(self, unique_id: str) -> Dict[str, Any]:
        file_urls = self._normalize_file_urls(self._resolve_file_url(self.node_params.get('file_url')))
        key_info = {
            'key': 'file_metadata',
            'file_content': 'file_content',
            'file_path': 'file_path',
            'image_file': 'image_file',
            'file_type': 'all',
            'file_parse_mode': ParseModeEnum.EXTRACT_TEXT,
            'file_content_size': self.node_params.get('file_content_size', 15000),
        }
        return self.parse_upload_file('file_url', key_info, file_urls)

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
