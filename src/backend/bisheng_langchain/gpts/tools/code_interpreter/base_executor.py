from abc import ABC, abstractmethod
from datetime import timedelta
import mimetypes
from typing import Any
from urllib.parse import urlparse

from loguru import logger
from minio import Minio

IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg')


class BaseExecutor(ABC):
    def __init__(self, minio: dict, **kwargs):
        self.minio = minio
        # 将代码生成的文件同步到本地的路径
        self.local_sync_path = kwargs.get('local_sync_path', None)

    @abstractmethod
    def run(self, code: str) -> Any:
        raise NotImplementedError()

    def upload_minio(
            self,
            object_name: str,
            file_path,
    ) -> str:
        # 初始化minio
        if not self.minio:
            return ""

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
        return minio_share.presigned_get_object(
            bucket_name=bucket,
            object_name=object_name,
            expires=timedelta(days=7),
        )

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
