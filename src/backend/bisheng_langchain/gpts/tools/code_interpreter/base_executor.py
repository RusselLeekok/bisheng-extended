from abc import ABC, abstractmethod
from datetime import timedelta
import mimetypes
from typing import Any
from urllib.parse import urlparse

from loguru import logger
from minio import Minio

IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg')
UTF8_TEXT_IO_PATCH_MARKER = '__bisheng_utf8_text_io_patch__'
UTF8_TEXT_IO_PATCH = f"""
# {UTF8_TEXT_IO_PATCH_MARKER}
import builtins as __bisheng_builtins
import pathlib as __bisheng_pathlib

if not getattr(__bisheng_builtins, '__bisheng_utf8_text_io_patched__', False):
    __bisheng_builtins.__bisheng_original_open__ = __bisheng_builtins.open
    __bisheng_pathlib.Path.__bisheng_original_open__ = __bisheng_pathlib.Path.open

    def __bisheng_utf8_open(
            file, mode='r', buffering=-1, encoding=None, errors=None,
            newline=None, closefd=True, opener=None):
        if encoding is None and 'b' not in mode:
            encoding = 'utf-8'
        return __bisheng_builtins.__bisheng_original_open__(
            file, mode, buffering, encoding, errors, newline, closefd, opener)

    def __bisheng_utf8_path_open(
            self, mode='r', buffering=-1, encoding=None, errors=None, newline=None):
        if encoding is None and 'b' not in mode:
            encoding = 'utf-8'
        return __bisheng_pathlib.Path.__bisheng_original_open__(
            self, mode, buffering, encoding, errors, newline)

    __bisheng_builtins.open = __bisheng_utf8_open
    __bisheng_pathlib.Path.open = __bisheng_utf8_path_open
    __bisheng_builtins.__bisheng_utf8_text_io_patched__ = True
"""


class BaseExecutor(ABC):
    def __init__(self, minio: dict, **kwargs):
        self.minio = self._normalize_minio_config(minio)
        # 将代码生成的文件同步到本地的路径
        self.local_sync_path = kwargs.get('local_sync_path', None)

    @abstractmethod
    def run(self, code: str) -> Any:
        raise NotImplementedError()

    @staticmethod
    def with_utf8_text_io(code: str) -> str:
        if UTF8_TEXT_IO_PATCH_MARKER in code:
            return code
        return UTF8_TEXT_IO_PATCH + '\n' + code

    def upload_minio(
            self,
            object_name: str,
            file_path,
    ) -> str:
        # 初始化minio
        self._validate_minio_config()

        minio_client = Minio(
            endpoint=self.minio.get('endpoint'),
            access_key=self.minio.get('access_key'),
            secret_key=self.minio.get('secret_key'),
            secure=self.minio.get('schema') or self.minio.get('secure'),
            cert_check=self.minio.get('cert_check'),
        )
        minio_share = Minio(
            endpoint=self.minio.get('sharepoint'),
            access_key=self.minio.get('access_key'),
            secret_key=self.minio.get('secret_key'),
            secure=self.minio.get('share_schema', False),
            cert_check=self.minio.get('share_cert_check', False),
        )
        bucket = self.minio.get('tmp_bucket', 'tmp-dir')
        logger.debug(
            'upload_file obj={} bucket={} file_path={}',
            object_name,
            bucket,
            file_path,
        )
        content_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        minio_client.fput_object(
            bucket_name=bucket,
            object_name=object_name,
            file_path=file_path,
            content_type=content_type,
        )
        share_link = minio_share.presigned_get_object(
            bucket_name=bucket,
            object_name=object_name,
            expires=timedelta(days=7),
        )
        return self.clear_minio_share_host(share_link)

    @staticmethod
    def _normalize_minio_config(minio: dict | None) -> dict:
        if not minio:
            return {}

        alias_map = {
            'MINIO_ENDPOINT': 'endpoint',
            'MINIO_SHAREPOINT': 'sharepoint',
            'MINIO_ACCESS_KEY': 'access_key',
            'MINIO_SECRET_KEY': 'secret_key',
            'SCHEMA': 'schema',
            'SECURE': 'secure',
            'CERT_CHECK': 'cert_check',
            'SHARE_SCHEMA': 'share_schema',
            'SHARE_CERT_CHECK': 'share_cert_check',
            'TMP_BUCKET': 'tmp_bucket',
        }
        normalized = dict(minio)
        for old_key, new_key in alias_map.items():
            if old_key in normalized and new_key not in normalized:
                normalized[new_key] = normalized[old_key]
        return normalized

    def _validate_minio_config(self) -> None:
        if not self.minio:
            raise ValueError('MinIO config is empty; generated files cannot be uploaded or signed.')

        required_keys = ('endpoint', 'sharepoint', 'access_key', 'secret_key')
        missing_keys = [key for key in required_keys if not self.minio.get(key)]
        if missing_keys:
            raise ValueError(f'MinIO config missing required keys: {", ".join(missing_keys)}')

    def get_minio_share_host(self) -> str:
        minio_share = self.minio.get('sharepoint')
        if self.minio.get('share_schema', False):
            return f'https://{minio_share}'
        return f'http://{minio_share}'

    def clear_minio_share_host(self, file_url: str) -> str:
        return file_url.replace(self.get_minio_share_host(), '')

    @staticmethod
    def build_image_markdown_list(file_list: list[str]) -> list[str]:
        markdown_list = []
        for index, file_url in enumerate(file_list, start=1):
            if not file_url:
                continue
            if urlparse(file_url).path.lower().endswith(IMAGE_EXTENSIONS):
                markdown_list.append(f'![generated image {index}]({file_url})')
        return markdown_list

    def close(self) -> None:
        pass
