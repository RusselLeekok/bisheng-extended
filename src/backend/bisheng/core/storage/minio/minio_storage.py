import json
import os
import asyncio
from abc import ABC
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from typing import BinaryIO, Union, Optional

import minio
import miniopy_async
import miniopy_async.commonconfig as miniopy_async_commonconfig
from loguru import logger

from bisheng.core.config.settings import MinioConf
from bisheng.core.storage.base import BaseStorage


class MinioStorage(BaseStorage, ABC):
    """MinIO storage backend implementation."""

    def __init__(self, minio_config: MinioConf):
        self.minio_config = minio_config
        self.bucket = minio_config.public_bucket
        self.tmp_bucket = minio_config.tmp_bucket

        self.minio_client_sync = minio.Minio(
            endpoint=minio_config.endpoint,
            access_key=minio_config.access_key,
            secret_key=minio_config.secret_key,
            secure=minio_config.secure,
            cert_check=minio_config.cert_check
        )

        self.minio_client = miniopy_async.Minio(
            endpoint=minio_config.endpoint,
            access_key=minio_config.access_key,
            secret_key=minio_config.secret_key,
            secure=minio_config.secure,
            cert_check=minio_config.cert_check
        )
        self._init_bucket_conf()

    def _init_bucket_conf(self):
        # create need bucket
        self.create_bucket_sync(bucket_name=self.bucket)
        self.create_bucket_sync(bucket_name=self.tmp_bucket)

        # set knowledge chunk images anonymous read policy
        anonymous_read_policy = {
            "Version": "2012-10-17",
            "Statement": [{
                "Effect": "Allow",
                "Principal": {
                    "AWS": ["*"]
                },
                "Action": ["s3:GetObject"],
                "Resource": [f"arn:aws:s3:::{self.bucket}/knowledge/images/*",
                             f"arn:aws:s3:::{self.bucket}/tmp/images/*"]
            }]
        }
        try:
            policy = self.minio_client_sync.get_bucket_policy(self.bucket)
        except Exception as e:
            if str(e).find('NoSuchBucketPolicy') == -1:
                raise e
            self.minio_client_sync.set_bucket_policy(self.bucket, json.dumps(anonymous_read_policy))

        self._disable_tmp_bucket_lifecycle()

    def _disable_tmp_bucket_lifecycle(self):
        try:
            self.minio_client_sync.delete_bucket_lifecycle(self.tmp_bucket)
            logger.info("tmp_bucket_lifecycle_deleted bucket={}", self.tmp_bucket)
        except Exception as e:
            if 'NoSuchLifecycleConfiguration' not in str(e):
                logger.warning("tmp_bucket_lifecycle_delete_failed bucket={} error={}", self.tmp_bucket, e)

    def _get_tmp_bucket_cleanup_threshold_bytes(self) -> int:
        max_bytes = max(int(self.minio_config.tmp_bucket_max_bytes or 0), 0)
        threshold = float(self.minio_config.tmp_bucket_cleanup_threshold or 0)
        if threshold <= 0:
            return 0
        if threshold > 1:
            threshold = threshold / 100
        return int(max_bytes * min(threshold, 1))

    @staticmethod
    def _object_timestamp(last_modified) -> float:
        if not last_modified:
            return 0
        try:
            return last_modified.timestamp()
        except Exception:
            return 0

    @staticmethod
    def _get_upload_size(file: Union[bytes, BinaryIO, Path, str], kwargs: dict) -> int:
        if 'length' in kwargs and kwargs['length'] is not None:
            return int(kwargs['length'])

        if isinstance(file, bytes):
            return len(file)

        if isinstance(file, (Path, str)):
            try:
                return os.path.getsize(str(file))
            except OSError:
                return 0

        try:
            if hasattr(file, "getbuffer"):
                return file.getbuffer().nbytes
            if hasattr(file, "fileno"):
                return os.fstat(file.fileno()).st_size
            if hasattr(file, "tell") and hasattr(file, "seek"):
                current = file.tell()
                file.seek(0, 2)
                size = file.tell()
                file.seek(current)
                return size
        except Exception:
            logger.debug("tmp_bucket_upload_size_unknown")
        return 0

    def cleanup_tmp_bucket_sync(self, incoming_size: int = 0,
                                preserve_object_names: Optional[set[str]] = None) -> int:
        threshold_bytes = self._get_tmp_bucket_cleanup_threshold_bytes()
        if threshold_bytes <= 0:
            return 0

        preserve_object_names = preserve_object_names or set()
        objects = []
        total_size = 0
        for item in self.minio_client_sync.list_objects(self.tmp_bucket, recursive=True):
            object_name = getattr(item, 'object_name', None)
            size = int(getattr(item, 'size', 0) or 0)
            if not object_name:
                continue
            total_size += size
            objects.append((object_name, size, self._object_timestamp(getattr(item, 'last_modified', None))))

        if total_size + max(incoming_size, 0) <= threshold_bytes:
            return 0

        target_size = max(threshold_bytes - max(incoming_size, 0), 0)
        deleted_count = 0
        for object_name, size, _ in sorted(objects, key=lambda one: one[2]):
            if object_name in preserve_object_names:
                continue
            try:
                self.minio_client_sync.remove_object(self.tmp_bucket, object_name)
                total_size -= size
                deleted_count += 1
            except Exception as e:
                logger.warning("tmp_bucket_cleanup_remove_failed bucket={} object={} error={}",
                               self.tmp_bucket, object_name, e)
            if total_size <= target_size:
                break

        if deleted_count:
            logger.info("tmp_bucket_cleanup_done bucket={} deleted={} incoming_size={} total_after={} threshold={}",
                        self.tmp_bucket, deleted_count, incoming_size, total_size, threshold_bytes)
        return deleted_count

    async def cleanup_tmp_bucket(self, incoming_size: int = 0,
                                 preserve_object_names: Optional[set[str]] = None) -> int:
        return await asyncio.to_thread(
            self.cleanup_tmp_bucket_sync,
            incoming_size,
            preserve_object_names,
        )

    def _cleanup_tmp_bucket_before_upload_sync(self, object_name: str, incoming_size: int):
        try:
            self.cleanup_tmp_bucket_sync(
                incoming_size=incoming_size,
                preserve_object_names={object_name},
            )
        except Exception as e:
            logger.warning("tmp_bucket_cleanup_before_upload_failed bucket={} object={} error={}",
                           self.tmp_bucket, object_name, e)

    async def _cleanup_tmp_bucket_before_upload(self, object_name: str, incoming_size: int):
        try:
            await self.cleanup_tmp_bucket(
                incoming_size=incoming_size,
                preserve_object_names={object_name},
            )
        except Exception as e:
            logger.warning("tmp_bucket_cleanup_before_upload_failed bucket={} object={} error={}",
                           self.tmp_bucket, object_name, e)

    async def create_bucket(self, bucket_name: str) -> None:
        if not await self.minio_client.bucket_exists(bucket_name):
            await self.minio_client.make_bucket(bucket_name)

    def create_bucket_sync(self, bucket_name: str) -> None:
        if not self.minio_client_sync.bucket_exists(bucket_name):
            self.minio_client_sync.make_bucket(bucket_name)

    async def check_bucket_exists(self, bucket_name: str) -> bool:
        return await self.minio_client.bucket_exists(bucket_name)

    def check_bucket_exists_sync(self, bucket_name: str) -> bool:
        return self.minio_client_sync.bucket_exists(bucket_name)

    async def get_all_buckets(self) -> list:
        return await self.minio_client.list_buckets()

    def get_all_buckets_sync(self) -> list:
        return self.minio_client_sync.list_buckets()

    async def remove_bucket(self, bucket_name: str) -> None:
        if await self.minio_client.bucket_exists(bucket_name):
            await self.minio_client.remove_bucket(bucket_name)

    def remove_bucket_sync(self, bucket_name: str) -> None:
        if self.minio_client_sync.bucket_exists(bucket_name):
            self.minio_client_sync.remove_bucket(bucket_name)

    async def put_object(self, *, bucket_name: Optional[str] = None, object_name: str,
                         file: Union[bytes, BinaryIO, Path, str],
                         content_type: str = "application/octet-stream", **kwargs) -> None:
        if bucket_name is None:
            bucket_name = self.bucket

        is_tmp_bucket = bucket_name == self.tmp_bucket
        if is_tmp_bucket:
            await self._cleanup_tmp_bucket_before_upload(object_name, self._get_upload_size(file, kwargs))

        #
        if isinstance(file, (Path, str)):
            file_path = str(file)
            await self.minio_client.fput_object(
                bucket_name=bucket_name,
                object_name=object_name,
                file_path=file_path,
                content_type=content_type,
                **kwargs
            )
            if is_tmp_bucket:
                await self._cleanup_tmp_bucket_before_upload(object_name, 0)
            return

        data_stream = file

        if isinstance(file, bytes):
            data_stream = BytesIO(file)

        if 'length' not in kwargs:
            try:
                if hasattr(data_stream, "getbuffer"):
                    kwargs['length'] = data_stream.getbuffer().nbytes

                elif hasattr(data_stream, "fileno"):
                    kwargs['length'] = os.fstat(data_stream.fileno()).st_size

                else:
                    data_stream.seek(0, 2)
                    kwargs['length'] = data_stream.tell()
                    data_stream.seek(0)

            except Exception as e:
                raise ValueError(f"Could not determine file length for upload: {str(e)}")

        if hasattr(data_stream, "seek") and callable(data_stream.seek):
            data_stream.seek(0)

        await self.minio_client.put_object(
            bucket_name=bucket_name,
            object_name=object_name,
            data=data_stream,
            content_type=content_type,
            **kwargs
        )
        if is_tmp_bucket:
            await self._cleanup_tmp_bucket_before_upload(object_name, 0)

    def put_object_sync(self, *, bucket_name: Optional[str] = None, object_name: str,
                        file: Union[bytes, BinaryIO, Path, str],
                        content_type: str = "application/octet-stream", **kwargs) -> None:

        if bucket_name is None:
            bucket_name = self.bucket

        is_tmp_bucket = bucket_name == self.tmp_bucket
        if is_tmp_bucket:
            self._cleanup_tmp_bucket_before_upload_sync(object_name, self._get_upload_size(file, kwargs))

        if isinstance(file, (Path, str)):
            file_path = str(file)
            self.minio_client_sync.fput_object(
                bucket_name=bucket_name,
                object_name=object_name,
                file_path=file_path,
                content_type=content_type,
                **kwargs
            )
            if is_tmp_bucket:
                self._cleanup_tmp_bucket_before_upload_sync(object_name, 0)
            return

        data_stream = file

        if isinstance(file, bytes):
            data_stream = BytesIO(file)

        if 'length' not in kwargs:
            try:
                if hasattr(data_stream, "getbuffer"):
                    kwargs['length'] = data_stream.getbuffer().nbytes

                elif hasattr(data_stream, "fileno"):
                    try:
                        kwargs['length'] = os.fstat(data_stream.fileno()).st_size
                    except Exception:

                        data_stream.seek(0, 2)
                        kwargs['length'] = data_stream.tell()
                        data_stream.seek(0)
                else:
                    data_stream.seek(0, 2)
                    kwargs['length'] = data_stream.tell()
                    data_stream.seek(0)

            except Exception as e:
                raise ValueError(f"Could not determine file length for upload: {str(e)}")

        if hasattr(data_stream, "seek") and callable(data_stream.seek):
            data_stream.seek(0)

        self.minio_client_sync.put_object(
            bucket_name=bucket_name,
            object_name=object_name,
            data=data_stream,
            content_type=content_type,
            **kwargs
        )
        if is_tmp_bucket:
            self._cleanup_tmp_bucket_before_upload_sync(object_name, 0)

    async def put_object_tmp(self, object_name: str, file: Union[bytes, BinaryIO, Path, str],
                             content_type: str = "application/octet-stream", **kwargs) -> None:
        await self.put_object(
            bucket_name=self.tmp_bucket,
            object_name=object_name,
            file=file,
            content_type=content_type,
            **kwargs
        )

    def put_object_tmp_sync(self, object_name: str, file: Union[bytes, BinaryIO, Path, str],
                            content_type: str = "application/octet-stream", **kwargs) -> None:
        self.put_object_sync(
            bucket_name=self.tmp_bucket,
            object_name=object_name,
            file=file,
            content_type=content_type,
            **kwargs
        )

    async def get_object(self, bucket_name: Optional[str] = None, object_name: str = None) -> bytes | None:

        if bucket_name is None:
            bucket_name = self.bucket

        if object_name is None:
            raise ValueError("get_object: object_name must be provided")

        response = await self.minio_client.get_object(bucket_name, object_name)

        try:
            data = await response.read()
            return data
        except Exception:
            raise

        finally:
            response.close()

    def get_object_sync(self, bucket_name: Optional[str] = None, object_name: str = None) -> bytes | None:

        if bucket_name is None:
            bucket_name = self.bucket

        if object_name is None:
            raise ValueError("get_object_sync: object_name must be provided")

        response = self.minio_client_sync.get_object(bucket_name, object_name)

        try:
            data = response.read()
            return data
        except Exception:
            raise

        finally:
            response.close()
            response.release_conn()

    async def object_exists(self, bucket_name: Optional[str] = None, object_name: str = None) -> bool:

        if not bucket_name:
            bucket_name = self.bucket

        if not object_name:
            logger.warning("object_exists_sync: object_name must be provided")
            return False

        try:
            await self.minio_client.stat_object(bucket_name, object_name)
            return True
        except Exception as e:
            if 'code: NoSuchKey' in str(e):
                return False
            raise e

    def object_exists_sync(self, bucket_name: Optional[str] = None, object_name: str = None) -> bool:

        if not bucket_name:
            bucket_name = self.bucket

        if not object_name:
            logger.warning("object_exists_sync: object_name must be provided")
            return False

        try:
            self.minio_client_sync.stat_object(bucket_name, object_name)
            return True
        except Exception as e:
            if 'code: NoSuchKey' in str(e):
                return False
            raise e

    async def copy_object(self, source_bucket: str = None, source_object: str = None,
                          dest_bucket: str = None, dest_object: str = None) -> None:

        if source_bucket is None:
            source_bucket = self.tmp_bucket

        if dest_bucket is None:
            dest_bucket = self.bucket

        source = miniopy_async_commonconfig.CopySource(
            bucket_name=source_bucket,
            object_name=source_object
        )
        await self.minio_client.copy_object(
            bucket_name=dest_bucket,
            object_name=dest_object,
            source=source
        )

    def copy_object_sync(self, source_bucket: str = None, source_object: str = None,
                         dest_bucket: str = None, dest_object: str = None) -> None:

        if source_bucket is None:
            source_bucket = self.tmp_bucket

        if dest_bucket is None:
            dest_bucket = self.bucket
        source = minio.commonconfig.CopySource(
            bucket_name=source_bucket,
            object_name=source_object
        )

        self.minio_client_sync.copy_object(
            bucket_name=dest_bucket,
            object_name=dest_object,
            source=source
        )

    async def remove_object(self, bucket_name: Optional[str] = None, object_name: str = None) -> None:
        if bucket_name is None:
            bucket_name = self.bucket

        if object_name is None:
            raise ValueError("remove_object: object_name must be provided")

        await self.minio_client.remove_object(bucket_name, object_name)

    def remove_object_sync(self, bucket_name: Optional[str] = None, object_name: str = None) -> None:
        if bucket_name is None:
            bucket_name = self.bucket

        if object_name is None:
            raise ValueError("remove_object_sync: object_name must be provided")

        self.minio_client_sync.remove_object(bucket_name, object_name)

    async def get_share_link(self, object_name, bucket=None, clear_host: bool = True, expire_days: int = 7) -> str:
        """
        DapatkanminioFile sharing link
        :param object_name:
        :param bucket:
        :param clear_host:  Do you want to removehost<g id="Bold">Address:</g> urlVia FrontendnginxProxy Access
        :param expire_days:  Link expiration time,  days
        :return:
        """

        if bucket is None:
            bucket = self.bucket
        # filepath "/" There will be at the beginningnginxQuestions
        if object_name[0] == '/':
            object_name = object_name[1:]

        share_link = await self.minio_client.presigned_get_object(bucket, object_name,
                                                                  expires=timedelta(days=expire_days))
        if clear_host:
            share_link = self.clear_minio_share_host(share_link)
        return share_link

    def get_share_link_sync(self, object_name, bucket=None, clear_host: bool = True, expire_days: int = 7) -> str:
        """
        Synchronous fetchminioFile sharing link, Default Removalhost<g id="Bold">Address:</g> urlwill go through the front endnginxProxy Access
        :param object_name:
        :param bucket:
        :param clear_host:  Do you want to removehost<g id="Bold">Address:</g> urlVia FrontendnginxProxy Access
        :param expire_days:  Link expiration time,  days
        :return:
        """

        if bucket is None:
            bucket = self.bucket
        # filepath "/" There will be at the beginningnginxQuestions
        if object_name[0] == '/':
            object_name = object_name[1:]

        share_link = self.minio_client_sync.presigned_get_object(bucket, object_name,
                                                                 expires=timedelta(days=expire_days))
        if clear_host:
            share_link = self.clear_minio_share_host(share_link)
        return share_link

    def get_minio_share_host(self) -> str:
        """
        Dapatkanminio share host
        """
        minio_share = self.minio_config.sharepoint
        if self.minio_config.share_schema:
            return f'https://{minio_share}'
        return f'http://{minio_share}'

    def clear_minio_share_host(self, file_url: str):
        """
         TODO The logical solution is to deploy ahttpsright of privacyminioUse with front-end
         to be erasedurlhitting the nail on the headminio share<g id="Bold">Address:</g> Let the front end throughnginxProxy to access resources
        """
        share_host = self.get_minio_share_host()

        return file_url.replace(share_host, '')

    async def close(self) -> None:
        """Close Minio Client link"""
        await self.minio_client.close_session()
        self.close_sync()

    def close_sync(self) -> None:
        """Sync off Minio Client link"""
        try:
            session = getattr(self.minio_client, "_session", None)
            if session:
                try:
                    asyncio.run(self.minio_client.close_session())
                except RuntimeError:
                    logger.warning("Unable to close async Minio session from sync cleanup")
        finally:
            if hasattr(self, "minio_client_sync"):
                del self.minio_client_sync
