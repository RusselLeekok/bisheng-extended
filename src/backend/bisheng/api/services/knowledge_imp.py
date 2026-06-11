import asyncio
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import aiofiles
import requests
from langchain.embeddings.base import Embeddings
from langchain.schema.document import Document
from langchain.text_splitter import CharacterTextSplitter
from langchain.vectorstores.base import VectorStore
from langchain_community.document_loaders import (
    BSHTMLLoader,
    PyPDFLoader,
    TextLoader,
    UnstructuredPowerPointLoader,
    UnstructuredWordDocumentLoader,
)
from loguru import logger
from pymilvus import Collection
from sqlalchemy import func, or_
from sqlmodel import select

from bisheng.api.services.etl4lm_loader import Etl4lmLoader
from bisheng.api.services.mineru_loader import MineruLoader
from bisheng.api.services.libreoffice_converter import (
    convert_doc_to_docx,
    convert_ppt_to_pdf, convert_ppt_to_pptx,
)
from bisheng.api.services.md_from_pdf import is_pdf_damaged
from bisheng.api.services.patch_130 import (
    convert_file_to_md,
    combine_multiple_md_files_to_raw_texts,
)
from bisheng.api.v1.schemas import ExcelRule
from bisheng.common.constants.enums.telemetry import BaseTelemetryTypeEnum, ApplicationTypeEnum
from bisheng.common.constants.vectorstore_metadata import KNOWLEDGE_RAG_METADATA_SCHEMA
from bisheng.common.errcode import BaseErrorCode
from bisheng.common.errcode.knowledge import KnowledgeSimilarError, KnowledgeFileDeleteError, KnowledgeFileEmptyError, \
    KnowledgeFileChunkMaxError, KnowledgeLLMError, KnowledgeFileDamagedError, KnowledgeFileNotSupportedError, \
    KnowledgeEtl4lmTimeoutError, KnowledgeFileFailedError, KnowledgeExcelChunkMaxError, KnowledgeRecommendQuestionError
from bisheng.common.schemas.telemetry.event_data_schema import FileParseEventData
from bisheng.common.services import telemetry_service
from bisheng.common.services.config_service import settings
from bisheng.core.cache.redis_manager import get_redis_client_sync, get_redis_client
from bisheng.core.cache.utils import file_download
from bisheng.core.database import get_sync_db_session
from bisheng.core.logger import trace_id_var
from bisheng.core.storage.minio.minio_manager import get_minio_storage_sync, get_minio_storage
from bisheng.interface.embeddings.custom import FakeEmbedding
from bisheng.interface.importing.utils import import_vectorstore
from bisheng.interface.initialize.loading import instantiate_vectorstore
from bisheng.knowledge.domain.knowledge_rag import KnowledgeRag
from bisheng.knowledge.domain.models.knowledge import Knowledge, KnowledgeDao
from bisheng.knowledge.domain.models.knowledge_file import (
    KnowledgeFile,
    KnowledgeFileDao,
    KnowledgeFileStatus,
    ParseType,
    QAKnoweldgeDao,
    QAKnowledge,
    QAKnowledgeUpsert,
    QAStatus,
)
from bisheng.knowledge.domain.services.embedding_chunking import (
    EmbeddingChunkingError,
    EmbeddingChunkingStrategy,
)
from bisheng.knowledge.domain.schemas.knowledge_rag_schema import Metadata
from bisheng.llm.domain.services import LLMService
from bisheng.user.domain.models.user import UserDao
from bisheng.utils import md5_hash, util
from bisheng.utils.exceptions import EtlException, FileParseException
from bisheng_langchain.rag.extract_info import extract_title, async_extract_title
from bisheng_langchain.text_splitter import ElemCharacterTextSplitter

filetype_load_map = {
    "txt": TextLoader,
    "pdf": PyPDFLoader,
    "html": BSHTMLLoader,
    "md": TextLoader,
    "docx": UnstructuredWordDocumentLoader,
    "pptx": UnstructuredPowerPointLoader,
}

MINERU_SUPPORTED_FILE_EXTENSIONS = {
    "pdf",
    "png",
    "jpg",
    "jpeg",
    "bmp",
    "webp",
    "tif",
    "tiff",
    "doc",
    "docx",
    "ppt",
    "pptx",
}

KNOWLEDGE_MIN_CHUNK_SIZE = 300
KNOWLEDGE_MERGED_CHUNK_MAX_SIZE = 2000
KNOWLEDGE_MAX_CHUNK_SIZE = 2000
KNOWLEDGE_SPECIAL_MAX_CHUNK_SIZE = 4000


def _normalize_min_chunk_size(value: Any) -> int:
    try:
        return max(int(value), KNOWLEDGE_MIN_CHUNK_SIZE)
    except (TypeError, ValueError):
        return KNOWLEDGE_MIN_CHUNK_SIZE


def _normalize_similarity_threshold(value: Any) -> float:
    if value is None:
        return settings.get_knowledge().embedding_similarity_threshold
    try:
        return min(max(float(value), 0.0), 1.0)
    except (TypeError, ValueError):
        return settings.get_knowledge().embedding_similarity_threshold


def _special_chunk_max_size(semantic_max_chunk_size: int) -> int:
    try:
        semantic_max = int(semantic_max_chunk_size)
    except (TypeError, ValueError):
        semantic_max = KNOWLEDGE_MAX_CHUNK_SIZE
    return min(max(semantic_max, KNOWLEDGE_MAX_CHUNK_SIZE), KNOWLEDGE_SPECIAL_MAX_CHUNK_SIZE)


def _should_use_mineru_loader(file_extension_name: str, knowledge_conf: Any) -> bool:
    loader_provider = getattr(knowledge_conf, "loader_provider", "etl4lm")
    return (
        loader_provider == "mineru"
        and file_extension_name in MINERU_SUPPORTED_FILE_EXTENSIONS
        and bool(getattr(knowledge_conf.mineru, "url", ""))
    )


def _load_documents_with_mineru(
        file_name: str,
        input_file: str,
        knowledge_id: Optional[int],
        mineru_settings: Any,
        request_kwargs_override: Optional[dict] = None,
) -> tuple[List[Document], Any, MineruLoader]:
    request_kwargs = _merge_mineru_request_kwargs(
        getattr(mineru_settings, "request_kwargs", {}) or {},
        request_kwargs_override,
    )
    loader = MineruLoader(
        file_name=file_name,
        file_path=input_file,
        url=mineru_settings.url,
        timeout=mineru_settings.timeout,
        headers=mineru_settings.headers,
        request_kwargs=request_kwargs,
        knowledge_id=knowledge_id,
    )
    documents = loader.load()
    partitions = parse_partitions(loader.partitions)
    return documents, partitions, loader


def _prepare_mineru_input_file(file_name: str, input_file: str, file_extension_name: str) -> tuple[str, str, bool]:
    if file_extension_name == "doc":
        converted_file = convert_doc_to_docx(input_doc_path=input_file)
        if not converted_file:
            raise Exception(f"failed to convert {file_name} to docx, please check backend log. Ensure LibreOffice or Microsoft Word is installed.")
        return f"{file_name.rsplit('.', 1)[0]}.docx", converted_file, True

    if file_extension_name == "ppt":
        converted_file = convert_ppt_to_pptx(input_path=input_file)
        if not converted_file:
            return file_name, input_file, False
        return f"{file_name.rsplit('.', 1)[0]}.pptx", converted_file, True

    return file_name, input_file, True


async def _async_load_documents_with_mineru(
        file_name: str,
        input_file: str,
        knowledge_id: Optional[int],
        mineru_settings: Any,
        request_kwargs_override: Optional[dict] = None,
) -> tuple[List[Document], Any, MineruLoader]:
    request_kwargs = _merge_mineru_request_kwargs(
        getattr(mineru_settings, "request_kwargs", {}) or {},
        request_kwargs_override,
    )
    loader = MineruLoader(
        file_name=file_name,
        file_path=input_file,
        url=mineru_settings.url,
        timeout=mineru_settings.timeout,
        headers=mineru_settings.headers,
        request_kwargs=request_kwargs,
        knowledge_id=knowledge_id,
    )
    documents = await loader.aload()
    partitions = parse_partitions(loader.partitions)
    return documents, partitions, loader


def _merge_mineru_request_kwargs(global_kwargs: dict, override_kwargs: Optional[dict] = None) -> dict:
    request_kwargs = dict(global_kwargs or {})
    for key, value in (override_kwargs or {}).items():
        if value is None:
            request_kwargs.pop(key, None)
        else:
            request_kwargs[key] = value
    return request_kwargs


def _metadata_value(metadata: Any, key: str, default: Any = None) -> Any:
    if isinstance(metadata, dict):
        return metadata.get(key, default)
    return getattr(metadata, key, default)


def _metadata_max_chunk_size(metadata: Any, special_max_chunk_size: int) -> int:
    chunk_type = _metadata_value(metadata, "chunk_type")
    quality_flags = _metadata_value(metadata, "quality_flags", "") or ""
    if chunk_type in {"Table", "toc"} or "semantic_chunk" in quality_flags.split(","):
        return special_max_chunk_size
    return KNOWLEDGE_MAX_CHUNK_SIZE


def _documents_to_raw_parse_result(documents: List[Document], file_name: str) -> tuple[List[str], List[Metadata]]:
    documents = [doc for doc in documents if (doc.page_content or "").strip()]
    raw_texts = [doc.page_content or "" for doc in documents]
    metadatas = [
        Metadata(
            bbox=json.dumps({"bboxes": doc.metadata.get("bboxes", "")}),
            page=doc.metadata.get("page", 0),
            document_name=file_name,
            abstract=doc.metadata.get("title", ""),
            chunk_index=index,
            source_start=_metadata_source_offset(doc.metadata.get("source_start")),
            source_end=_metadata_source_offset(doc.metadata.get("source_end")),
            overlap_context=_metadata_text(doc.metadata.get("overlap_context")),
            doc_title=_metadata_text(doc.metadata.get("doc_title")),
            sub_document=_metadata_text(doc.metadata.get("sub_document")),
            section_path=_metadata_text(doc.metadata.get("section_path")),
            chunk_type=_metadata_text(doc.metadata.get("chunk_type")),
            page_start=_metadata_source_offset(doc.metadata.get("page_start")),
            page_end=_metadata_source_offset(doc.metadata.get("page_end")),
            table_name=_metadata_text(doc.metadata.get("table_name")),
            row_range=_metadata_text(doc.metadata.get("row_range")),
            quality_flags=_metadata_text(doc.metadata.get("quality_flags")),
            quality_score=_metadata_score(doc.metadata.get("quality_score")),
            parent_start=_metadata_source_offset(doc.metadata.get("parent_start")),
            parent_end=_metadata_source_offset(doc.metadata.get("parent_end")),
            user_metadata={},
        )
        for index, doc in enumerate(documents)
    ]
    return raw_texts, metadatas


def _maybe_json_loads(value: Any) -> Any:
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def _load_preview_parse_cache(preview_cache_key: str) -> tuple[List[str], List[Metadata], str, Any, str]:
    all_chunk_info = KnowledgeUtils.get_preview_cache(preview_cache_key)
    if not all_chunk_info:
        return [], [], "", None, ""

    texts, metadatas = [], []
    for key, val in sorted(all_chunk_info.items(), key=lambda item: int(item[0])):
        texts.append(val["text"])
        metadatas.append(Metadata(**val["metadata"]))

    redis_client = get_redis_client_sync()
    parse_type = _maybe_json_loads(redis_client.get(f"{preview_cache_key}_parse_type")) or ParseType.UN_ETL4LM.value
    partitions = _maybe_json_loads(redis_client.get(f"{preview_cache_key}_partitions"))
    chunking_warning = _maybe_json_loads(redis_client.get(f"{preview_cache_key}_chunking_warning")) or ""
    return texts, metadatas, parse_type, partitions, chunking_warning


class KnowledgeUtils:
    # Used to distinguishchunkand automated production summary content  Format e.g. Filename\nDocument Summary\n--------\n chunkContents
    chunk_split = "\n----------\n"

    @classmethod
    def get_preview_cache_key(cls, knowledge_id: int, file_path: str, md5_value=None) -> str:
        if not md5_value:
            md5_value = md5_hash(file_path)
        return f"preview_file_chunk:{knowledge_id}:{md5_value}"

    @classmethod
    def aggregate_chunk_metadata(cls, chunk: str, metadata: dict) -> str:
        # Video Wall ProcessingchunkAndmetadatadata in to get a newchunk
        res = f"{{<file_title>{metadata.get('document_name', '')}</file_title>\n"
        if metadata.get("abstract", ""):
            res += f"<file_abstract>{metadata.get('abstract', '')}</file_abstract>\n"
        if metadata.get("doc_title", ""):
            res += f"<doc_title>{metadata.get('doc_title', '')}</doc_title>\n"
        if metadata.get("sub_document", ""):
            res += f"<sub_document>{metadata.get('sub_document', '')}</sub_document>\n"
        if metadata.get("section_path", ""):
            res += f"<section_path>{metadata.get('section_path', '')}</section_path>\n"
        if metadata.get("chunk_type", ""):
            res += f"<chunk_type>{metadata.get('chunk_type', '')}</chunk_type>\n"
        if metadata.get("table_name", ""):
            res += f"<table_name>{metadata.get('table_name', '')}</table_name>\n"
        if metadata.get("row_range", ""):
            res += f"<row_range>{metadata.get('row_range', '')}</row_range>\n"
        if metadata.get("overlap_context", ""):
            res += f"<overlap_context>{metadata.get('overlap_context', '')}</overlap_context>\n"
        res += f"<paragraph_content>{chunk}</paragraph_content>}}"
        return res

    @classmethod
    def chunk2promt(cls, chunk: str, metadata: dict) -> str:
        # Video Wall ProcessingchunkAndmetadatadata in to get a newchunk
        res = f"[file name]:{metadata.get('source', '')}\n[file content begin]\n{chunk}[file content end]\n"
        return res

    @classmethod
    def split_chunk_metadata(cls, chunk: str) -> str:
        # After stitching fromchunkis isolated from the originalchunk

        # Instructions are old stitching rules
        if not chunk.startswith("{<file_title>"):
            return chunk.split(cls.chunk_split)[-1]

        chunk = chunk.split("<paragraph_content>")[-1]
        chunk = chunk.split("</paragraph_content>")[0]
        return chunk

    @classmethod
    async def async_save_preview_cache(
            cls, cache_key, mapping: dict = None, chunk_index: int = 0, value: dict = None
    ):
        redis_client = await get_redis_client()
        if mapping is not None:
            if not mapping:
                return
            for key, val in mapping.items():
                await redis_client.ahset(
                    cache_key,
                    key=str(key),
                    value=json.dumps(val, ensure_ascii=False)
                )
        else:
            await redis_client.ahset(
                cache_key, key=str(chunk_index), value=json.dumps(value, ensure_ascii=False)
            )

    @classmethod
    def delete_preview_cache(cls, cache_key, chunk_index: int = None):
        redis_client = get_redis_client_sync()
        if chunk_index is None:
            redis_client.delete(cache_key)
            redis_client.delete(f"{cache_key}_parse_type")
            redis_client.delete(f"{cache_key}_file_path")
            redis_client.delete(f"{cache_key}_partitions")
            redis_client.delete(f"{cache_key}_chunking_warning")
        else:
            redis_client.hdel(cache_key, chunk_index)

    @classmethod
    def get_preview_cache(cls, cache_key, chunk_index: int = None) -> dict:
        redis_client = get_redis_client_sync()
        if chunk_index is None:
            all_chunk_info = redis_client.hgetall(cache_key)
            for key, value in all_chunk_info.items():
                all_chunk_info[key] = json.loads(value)
            return all_chunk_info
        else:
            chunk_info = redis_client.hget(cache_key, chunk_index)
            if chunk_info:
                chunk_info = json.loads(chunk_info)
            return chunk_info

    @classmethod
    async def async_get_preview_cache(cls, cache_key, chunk_index: int = None) -> dict:
        redis_client = await get_redis_client()
        if chunk_index is None:
            all_chunk_info = await redis_client.ahgetall(cache_key)
            for key, value in all_chunk_info.items():
                all_chunk_info[key] = json.loads(value)
            return all_chunk_info
        else:
            chunk_info = await redis_client.ahget(cache_key, chunk_index)
            if chunk_info:
                chunk_info = json.loads(chunk_info)
            return chunk_info

    @classmethod
    def get_knowledge_file_image_dir(cls, doc_id: str, knowledge_id: int = None) -> str:
        """Get file image atminioStorage directory for"""
        if knowledge_id:
            return f"knowledge/images/{knowledge_id}/{doc_id}"
        else:
            return f"tmp/images/{doc_id}"

    @classmethod
    def get_knowledge_file_object_name(cls, file_id: int, file_name: str) -> str:
        """Get Knowledge Base Source Files atminioStorage Path for"""
        file_ext = file_name.split(".")[-1]
        return f"original/{file_id}.{file_ext}"

    @classmethod
    def get_knowledge_bbox_file_object_name(cls, file_id: int) -> str:
        """Get the corresponding knowledge base filebboxFiles inminioStorage Path for"""
        return f"partitions/{file_id}.json"

    @classmethod
    def get_knowledge_preview_file_object_name(
            cls, file_id: int, file_name: str
    ) -> Optional[str]:
        """Get the preview file corresponding to the knowledge base file atminioStorage Path for This path is stored in the officialbucketand within"""
        file_ext = file_name.split(".")[-1]
        if file_ext == "doc":
            return f"preview/{file_id}.docx"
        elif file_ext in ["ppt", "pptx"]:
            return f"preview/{file_id}.pdf"
        # No preview required for other file types
        return None

    @classmethod
    def get_tmp_preview_file_object_name(cls, file_path: str) -> Optional[str]:
        """Get a temporary preview file atminioStorage Path for This path is stored in a temporarybucket"""
        file_name = os.path.basename(file_path)
        file_name_no_ext, file_ext = file_name.rsplit(".", 1)
        if file_ext == "doc":
            return f"preview/{file_name_no_ext}.docx"
        elif file_ext in ["ppt", "pptx"]:
            return f"preview/{file_name_no_ext}.pdf"
        # No preview required for other file types
        return None


def put_images_to_minio(local_image_dir, knowledge_id, doc_id):
    if not os.path.exists(local_image_dir):
        return

    minio_client = get_minio_storage_sync()

    files = [f for f in os.listdir(local_image_dir)]
    for file_name in files:
        local_file_name = f"{local_image_dir}/{file_name}"
        object_name = f"{KnowledgeUtils.get_knowledge_file_image_dir(doc_id, knowledge_id)}/{file_name}"
        with open(local_file_name, "rb") as file_obj:
            minio_client.put_object_sync(
                object_name=object_name, file=file_obj.read(), bucket_name=minio_client.bucket
            )


async def async_images_to_minio(local_image_dir, knowledge_id, doc_id):
    if not os.path.exists(local_image_dir):
        return

    minio_client = await get_minio_storage()

    files = [f for f in os.listdir(local_image_dir)]
    for file_name in files:
        local_file_name = f"{local_image_dir}/{file_name}"
        object_name = f"{KnowledgeUtils.get_knowledge_file_image_dir(doc_id, knowledge_id)}/{file_name}"
        async with aiofiles.open(local_file_name, "rb") as file_obj:
            await minio_client.put_object(
                object_name=object_name, file=await file_obj.read(), bucket_name=minio_client.bucket
            )


def _replace_mineru_image_paths_in_documents(documents: List[Document], local_image_dir: str, knowledge_id, doc_id):
    if not documents or not local_image_dir or not os.path.exists(local_image_dir) or not doc_id:
        return

    minio_client = get_minio_storage_sync()
    minio_image_path = f"/{minio_client.bucket}/{KnowledgeUtils.get_knowledge_file_image_dir(doc_id, knowledge_id)}"
    image_files = [file_name for file_name in os.listdir(local_image_dir) if file_name]
    if not image_files:
        return

    for doc in documents:
        content = doc.page_content or ""
        for file_name in image_files:
            content = content.replace(f"images/{file_name}", f"{minio_image_path}/{file_name}")
        doc.page_content = content


def _safe_update_knowledge_file(db_file: KnowledgeFile):
    try:
        return KnowledgeFileDao.update(db_file)
    except Exception as exc:
        file_id = getattr(db_file, "id", None)
        logger.warning("knowledge_file_update_failed file_id={} error={}", file_id, exc)
        if not file_id:
            return db_file
        try:
            status = KnowledgeFileStatus(getattr(db_file, "status"))
            KnowledgeFileDao.update_file_status(
                [file_id],
                status,
                getattr(db_file, "remark", None),
            )
        except Exception as fallback_exc:
            logger.warning(
                "knowledge_file_status_fallback_update_failed file_id={} error={}",
                file_id,
                fallback_exc,
            )
        return db_file


def process_file_task(
        knowledge: Knowledge,
        db_files: List[KnowledgeFile],
        separator: List[str],
        separator_rule: List[str],
        chunk_size: int,
        chunk_overlap: int,
        callback_url: str = None,
        extra_metadata: Dict = None,
        preview_cache_keys: List[str] = None,
        retain_images: int = 1,
        enable_formula: int = 1,
        force_ocr: int = 0,
        filter_page_header_footer: int = 0,
):
    """Working with Knowledge Files Tasks"""
    db_file_ids = [file.id for file in db_files]
    try:
        index_name = knowledge.index_name or knowledge.collection_name
        addEmbedding(
            knowledge.collection_name,
            index_name,
            knowledge.id,
            knowledge.model,
            separator,
            separator_rule,
            chunk_size,
            chunk_overlap,
            db_files,
            callback_url,
            extra_metadata,
            preview_cache_keys=preview_cache_keys,
            retain_images=retain_images,
            enable_formula=enable_formula,
            force_ocr=force_ocr,
            filter_page_header_footer=filter_page_header_footer,
        )
    except Exception as e:
        logger.exception("process_file_task error")
        new_files = KnowledgeFileDao.select_list(db_file_ids)
        new_files_map = {file.id: file for file in new_files}
        for file_id in db_file_ids:
            file = new_files_map.get(file_id)
            if file and file.status == KnowledgeFileStatus.PROCESSING.value:
                KnowledgeFileDao.update_file_status(
                    [file_id],
                    KnowledgeFileStatus.FAILED,
                    KnowledgeFileFailedError(exception=e).to_json_str(),
                )
        logger.info("update files failed status over")
        raise e


def delete_vector_files(file_ids: List[int], knowledge: Knowledge) -> bool:
    """ Delete vector data andesDATA """
    if not file_ids:
        return True
    logger.info(f"delete_files file_ids={file_ids} knowledge_id={knowledge.id}")
    logger.info("start init Milvus")
    # Deleting by metadata does not need a real embedding model. Use FakeEmbedding so files can still
    # be deleted after the knowledge embedding model is switched, offline, or removed.
    embeddings = FakeEmbedding()
    vector_client = decide_vectorstores(knowledge.collection_name, "Milvus", embeddings)
    logger.info("start init ES")
    index_name = knowledge.index_name or knowledge.collection_name
    es_client = decide_vectorstores(index_name, "ElasticKeywordsSearch", embeddings)
    # Automatically close purchase order aftercollectionIf it does not exist, it will not
    if vector_client.col:
        vector_client.col.delete(expr=f"document_id in {file_ids}", timeout=10)
    logger.info(f"delete_milvus file_ids={file_ids}")

    if es_client.client.indices.exists(index=index_name):
        res = es_client.client.delete_by_query(
            index=index_name,
            query={"terms": {"metadata.document_id": file_ids}},
        )
        logger.info(f"act=delete_es file_ids={file_ids} res={res}")

    return True


def delete_minio_files(file: KnowledgeFile):
    """Delete Knowledge Base Files inminioStorage on"""

    minio_client = get_minio_storage_sync()

    # Delete source file
    if file.object_name:
        minio_client.remove_object_sync(bucket_name=minio_client.bucket, object_name=file.object_name)

    # DeletebboxDoc.
    if file.bbox_object_name:
        minio_client.remove_object_sync(bucket_name=minio_client.bucket, object_name=file.bbox_object_name)

    # Delete ConvertedpdfDoc.
    minio_client.remove_object_sync(bucket_name=minio_client.bucket, object_name=f"{file.id}")

    # Delete preview file
    preview_object_name = KnowledgeUtils.get_knowledge_preview_file_object_name(
        file.id, file.file_name
    )
    if preview_object_name:
        minio_client.remove_object_sync(bucket_name=minio_client.bucket, object_name=preview_object_name)
    return True


def delete_knowledge_file_vectors(file_ids: List[int], clear_minio: bool = True):
    """Delete Knowledge File Information"""
    knowledge_files = KnowledgeFileDao.select_list(file_ids=file_ids)

    knowledge_ids = [file.knowledge_id for file in knowledge_files]
    knowledges = KnowledgeDao.get_list_by_ids(knowledge_ids)
    if len(knowledges) > 1:
        raise KnowledgeFileDeleteError()
    knowledge = knowledges[0]
    delete_vector_files(file_ids, knowledge)

    if clear_minio:
        for file in knowledge_files:
            delete_minio_files(file)
    return True


def decide_vectorstores(
        collection_name: str, vector_store: str, embedding: Embeddings, knowledge_id: int = None
) -> Union[VectorStore, Any]:
    """ vector db if used by query, must have knowledge_id"""
    param: dict = {"embedding": embedding}

    if vector_store == "ElasticKeywordsSearch":
        vector_config = settings.get_vectors_conf().elasticsearch.model_dump()
        if not vector_config:
            # No related configurations
            raise RuntimeError("vector_stores.elasticsearch not find in config.yaml")
        param["index_name"] = collection_name
        if isinstance(vector_config["ssl_verify"], str):
            vector_config["ssl_verify"] = eval(vector_config["ssl_verify"])

    elif vector_store == "Milvus":
        if knowledge_id and collection_name.startswith("partition"):
            param["partition_key"] = knowledge_id
        vector_config = settings.get_vectors_conf().milvus.model_dump()
        if not vector_config:
            # No related configurations
            raise RuntimeError("vector_stores.milvus not find in config.yaml")
        param["collection_name"] = collection_name
        vector_config.pop("partition_suffix", "")
        vector_config.pop("is_partition", "")
    else:
        raise RuntimeError("unknown vector store type")

    param.update(vector_config)
    class_obj = import_vectorstore(vector_store)
    return instantiate_vectorstore(vector_store, class_object=class_obj, params=param)


def decide_knowledge_llm(invoke_user_id: int) -> Any:
    """Get a summary of the knowledge basechunkright of privacy llmObjects"""
    # DapatkanllmConfigure
    knowledge_llm = LLMService.get_knowledge_llm()
    if not knowledge_llm.extract_title_model_id:
        # No related configurations
        return None

    # DapatkanllmObjects
    return LLMService.get_bisheng_llm_sync(
        model_id=knowledge_llm.extract_title_model_id,

        app_id=ApplicationTypeEnum.KNOWLEDGE_BASE.value,
        app_name=ApplicationTypeEnum.KNOWLEDGE_BASE.value,
        app_type=ApplicationTypeEnum.KNOWLEDGE_BASE,
        user_id=invoke_user_id)


async def async_decide_knowledge_llm(invoke_user_id: int) -> Any:
    """Get a summary of the knowledge basechunkright of privacy llmObjects"""
    # DapatkanllmConfigure
    knowledge_llm = await LLMService.aget_knowledge_llm()
    if not knowledge_llm.extract_title_model_id:
        # No related configurations
        return None

    # DapatkanllmObjects
    return await LLMService.get_bisheng_llm(
        model_id=knowledge_llm.extract_title_model_id,

        app_id=ApplicationTypeEnum.KNOWLEDGE_BASE.value,
        app_name=ApplicationTypeEnum.KNOWLEDGE_BASE.value,
        app_type=ApplicationTypeEnum.KNOWLEDGE_BASE,
        user_id=invoke_user_id)


def addEmbedding(
        collection_name: str,
        index_name: str,
        knowledge_id: int,
        model: str,
        separator: List[str],
        separator_rule: List[str],
        chunk_size: int,
        chunk_overlap: int,
        knowledge_files: List[KnowledgeFile],
        callback: str = None,
        extra_meta: Dict = None,
        preview_cache_keys: List[str] = None,
        retain_images: int = 1,
        enable_formula: int = 1,
        force_ocr: int = 0,
        filter_page_header_footer: int = 0,
):
    """Adding Files to Vector SumsesCunene"""

    logger.info("start init Milvus")
    vector_client = KnowledgeRag.init_knowledge_milvus_vectorstore_sync(knowledge_files[0].updater_id,
                                                                        knowledge_id=knowledge_id,
                                                                        metadata_schemas=KNOWLEDGE_RAG_METADATA_SCHEMA)
    logger.info("start init ES")
    es_client = KnowledgeRag.init_knowledge_es_vectorstore_sync(knowledge_id=knowledge_id,
                                                                metadata_schemas=KNOWLEDGE_RAG_METADATA_SCHEMA)
    minio_client = get_minio_storage_sync()
    for index, db_file in enumerate(knowledge_files):
        db_file_id = db_file.id
        db_file_name = db_file.file_name
        db_file_user_id = db_file.user_id
        # Try to get chunks of a file from the cache
        preview_cache_key = None
        if preview_cache_keys:
            preview_cache_key = (
                preview_cache_keys[index] if index < len(preview_cache_keys) else None
            )
        status = 'failed'
        try:
            logger.info(
                f"process_file_begin file_id={db_file_id} file_name={db_file_name}"
            )
            add_file_embedding(
                vector_client,
                es_client,
                minio_client,
                db_file,
                separator,
                separator_rule,
                chunk_size,
                chunk_overlap,
                extra_meta=extra_meta,
                preview_cache_key=preview_cache_key,
                # Added parameters
                retain_images=retain_images,
                knowledge_id=knowledge_id,
                enable_formula=enable_formula,
                force_ocr=force_ocr,
                filter_page_header_footer=filter_page_header_footer,
            )
            db_file.status = KnowledgeFileStatus.SUCCESS.value
            status = 'success'
        except FileParseException as e:
            logger.exception(
                f"process_file_fail file_id={db_file_id} file_name={db_file_name}"
            )
            db_file.status = KnowledgeFileStatus.FAILED.value
            if str(e).find("etl4lm server timeout") != -1:
                db_file.remark = KnowledgeEtl4lmTimeoutError(exception=e).to_json_str()
            else:
                db_file.remark = KnowledgeFileFailedError(exception=e).to_json_str()
            status = 'parse_failed'
        except BaseErrorCode as e:
            db_file.status = KnowledgeFileStatus.FAILED.value
            db_file.remark = e.to_json_str()
            status = 'failed'
        except Exception as e:
            logger.exception(
                f"process_file_fail file_id={db_file_id} file_name={db_file_name}"
            )
            db_file.status = KnowledgeFileStatus.FAILED.value
            db_file.remark = KnowledgeFileFailedError(exception=e).to_json_str()
            status = 'failed'
        finally:
            logger.info(
                f"process_file_end file_id={db_file_id} file_name={db_file_name}"
            )
            db_file_parse_type = db_file.parse_type
            db_file_status = db_file.status
            db_file_remark = db_file.remark
            _safe_update_knowledge_file(db_file)
            telemetry_service.log_event_sync(user_id=db_file_user_id,
                                             event_type=BaseTelemetryTypeEnum.FILE_PARSE,
                                             trace_id=trace_id_var.get(),
                                             event_data=FileParseEventData(
                                                 parse_type=db_file_parse_type,
                                                 status=status,
                                                 app_type=ApplicationTypeEnum.KNOWLEDGE_BASE
                                             ))

            if callback:
                inp = {
                    "file_name": db_file_name,
                    "file_status": db_file_status,
                    "file_id": db_file_id,
                    "error_msg": db_file_remark,
                }
                requests.post(url=callback, json=inp, timeout=3)


def add_file_embedding(
        vector_client,
        es_client,
        minio_client,
        db_file: KnowledgeFile,
        separator: List[str],
        separator_rule: List[str],
        chunk_size: int,
        chunk_overlap: int,
        extra_meta: Dict = None,
        preview_cache_key: str = None,
        knowledge_id: int = None,
        retain_images: int = 1,
        enable_formula: int = 1,
        force_ocr: int = 0,
        filter_page_header_footer: int = 0,
):
    # download original file
    logger.info(
        f"start download original file={db_file.id} file_name={db_file.file_name}"
    )

    file_url = minio_client.get_share_link_sync(db_file.object_name, clear_host=False)
    filepath, _ = file_download(file_url)
    file_ext = Path(db_file.file_name).suffix.lower()

    # Convert split_rule string to dict if needed
    excel_rule = ExcelRule()
    chunking_strategy = 2
    semantic_min_chunk_size = KNOWLEDGE_MIN_CHUNK_SIZE
    semantic_max_chunk_size = 1200
    semantic_chunk_overlap = 80
    semantic_max_chars_per_request = 100000
    similarity_threshold = None
    if db_file.split_rule and isinstance(db_file.split_rule, str):
        split_rule = json.loads(db_file.split_rule)
        if "excel_rule" in split_rule:
            excel_rule = ExcelRule(**split_rule["excel_rule"])
        chunking_strategy = split_rule.get("chunking_strategy", 2)
        semantic_min_chunk_size = split_rule.get("semantic_min_chunk_size", semantic_min_chunk_size)
        semantic_max_chunk_size = split_rule.get("semantic_max_chunk_size", semantic_max_chunk_size)
        semantic_chunk_overlap = split_rule.get("semantic_chunk_overlap", semantic_chunk_overlap)
        semantic_max_chars_per_request = split_rule.get(
            "semantic_max_chars_per_request", semantic_max_chars_per_request
        )
        similarity_threshold = split_rule.get("similarity_threshold", similarity_threshold)
    semantic_min_chunk_size = _normalize_min_chunk_size(semantic_min_chunk_size)
    texts, metadatas, parse_type, partitions, chunking_warning = [], [], ParseType.UN_ETL4LM.value, [], ""

    if preview_cache_key:
        texts, metadatas, parse_type, partitions, chunking_warning = _load_preview_parse_cache(preview_cache_key)
        if texts:
            logger.info(
                f"use_preview_parse_cache file={db_file.id} file_name={db_file.file_name}"
            )

    if not texts:
        # # extract text from file
        try:
            from bisheng.knowledge.rag.file_parse_pipeline import FileParseRequest, KnowledgeFilePipeline

            pipeline_result = KnowledgeFilePipeline(FileParseRequest(
                invoke_user_id=db_file.user_id,
                input_file=filepath,
                file_name=db_file.file_name,
                separator=separator,
                separator_rule=separator_rule,
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
                knowledge_id=knowledge_id,
                retain_images=retain_images,
                enable_formula=enable_formula,
                force_ocr=force_ocr,
                filter_page_header_footer=filter_page_header_footer,
                excel_rule=excel_rule,
                chunking_strategy=chunking_strategy,
                semantic_min_chunk_size=semantic_min_chunk_size,
                semantic_max_chunk_size=semantic_max_chunk_size,
                semantic_chunk_overlap=semantic_chunk_overlap,
                semantic_max_chars_per_request=semantic_max_chars_per_request,
                similarity_threshold=similarity_threshold,
            )).run()
            texts = pipeline_result.texts
            metadatas = pipeline_result.metadatas
            parse_type = pipeline_result.parse_type
            partitions = pipeline_result.partitions
            chunking_warning = pipeline_result.chunking_warning
        except EtlException as e:
            db_file.parse_type = ParseType.ETL4LM.value
            raise FileParseException(str(e)) from e
        except BaseErrorCode as e:
            raise e
        except Exception as e:
            raise FileParseException(str(e)) from e

    if len(texts) == 0:
        raise KnowledgeFileEmptyError()
    special_max_chunk_size = _special_chunk_max_size(semantic_max_chunk_size)
    for index, one in enumerate(texts):
        max_chunk_size = _metadata_max_chunk_size(metadatas[index], special_max_chunk_size)
        if len(one) > max_chunk_size:
            if file_ext in (".xlsx", ".xls", ".csv"):
                raise KnowledgeExcelChunkMaxError()
            raise KnowledgeFileChunkMaxError()
        # On Inbound Stitching file names and document summaries
        texts[index] = KnowledgeUtils.aggregate_chunk_metadata(one, metadatas[index].model_dump())

    db_file.parse_type = parse_type
    if chunking_warning:
        db_file.remark = chunking_warning
    # StorageocrIdentifiedpartitions<g id="Bold">Result</g>
    if partitions:
        partition_data = json.dumps(partitions, ensure_ascii=False).encode("utf-8")
        db_file.bbox_object_name = KnowledgeUtils.get_knowledge_bbox_file_object_name(
            db_file.id
        )
        minio_client.put_object_sync(
            bucket_name=minio_client.bucket,
            object_name=db_file.bbox_object_name,
            file=partition_data, content_type="application/json",
        )

    logger.info(
        f"chunk_split file={db_file.id} file_name={db_file.file_name} size={len(texts)}"
    )
    uploader = UserDao.get_user(user_id=db_file.user_id).user_name
    if db_file.updater_id:
        updater = UserDao.get_user(user_id=db_file.updater_id).user_name
    else:
        updater = uploader
    for metadata in metadatas:
        _normalize_vector_metadata(metadata)
        metadata.document_id = db_file.id
        metadata.knowledge_id = db_file.knowledge_id
        if extra_meta:
            metadata.user_metadata = metadata.user_metadata.update(extra_meta)
        metadata.upload_time = int(db_file.create_time.timestamp())
        metadata.update_time = int(db_file.update_time.timestamp())
        metadata.uploader = uploader
        metadata.updater = updater

    metadatas = [metadata.model_dump() for metadata in metadatas]
    logger.info(f"add_vectordb file={db_file.id} file_name={db_file.file_name}")
    # Depositmilvus
    vector_client.add_texts(texts=texts, metadatas=metadatas)

    logger.info(f"add_es file={db_file.id} file_name={db_file.file_name}")
    # Deposites
    es_client.add_texts(texts=texts, metadatas=metadatas)

    logger.info(f"add_complete file={db_file.id} file_name={db_file.file_name}")

    if preview_cache_key:
        KnowledgeUtils.delete_preview_cache(preview_cache_key)

    if file_ext in (".doc", ".ppt", ".pptx"):
        tmp_preview_file = KnowledgeUtils.get_tmp_preview_file_object_name(filepath)

        preview_object_name = KnowledgeUtils.get_knowledge_preview_file_object_name(
            db_file.id, db_file.file_name
        )
        logger.info(
            f"upload_preview_file_to_minio file={db_file.id} tmp_object_name={tmp_preview_file}, preview_object_name={preview_object_name}"
        )
        if minio_client.object_exists_sync(minio_client.tmp_bucket, tmp_preview_file):
            minio_client.copy_object_sync(
                source_object=tmp_preview_file,
                dest_object=preview_object_name,
                source_bucket=minio_client.tmp_bucket,
                dest_bucket=minio_client.bucket,
            )
        logger.info(
            f"upload_preview_file_over file={db_file.id} tmp_object_name={tmp_preview_file}, preview_object_name={preview_object_name}"
        )
    elif file_ext == ".docx":
        # special logic for docx replace original file
        filepath_dir = os.path.dirname(filepath)
        docx_fixed_path = os.path.join(filepath_dir, "tmp")
        docx_fixed_path = os.path.join(docx_fixed_path, os.path.basename(filepath))
        if os.path.exists(docx_fixed_path):
            # replace original docx file
            minio_client.put_object_sync(
                bucket_name=minio_client.bucket,
                object_name=db_file.object_name,
                file=docx_fixed_path)


def add_text_into_vector(
        vector_client,
        es_client,
        db_file: KnowledgeFile,
        texts: List[str],
        metadatas: List[dict],
):
    logger.info(f"add_vectordb file={db_file.id} file_name={db_file.file_name}")
    # Depositmilvus
    vector_client.add_texts(texts=texts, metadatas=metadatas)

    logger.info(f"add_es file={db_file.id} file_name={db_file.file_name}")
    # Deposites
    es_client.add_texts(texts=texts, metadatas=metadatas)


def parse_partitions(partitions: List[Any]) -> Dict:
    """Resolve BuildbboxCorrespondence with text"""
    if not partitions:
        return {}
    res = {}
    for part_index, part in enumerate(partitions):
        bboxes = part["metadata"]["extra_data"]["bboxes"]
        indexes = part["metadata"]["extra_data"]["indexes"]
        pages = part["metadata"]["extra_data"]["pages"]
        text = part["text"]
        for index, bbox in enumerate(bboxes):
            key = f"{pages[index]}-" + "-".join([str(int(one)) for one in bbox])
            if index == len(bboxes) - 1:
                val = text[indexes[index][0]:]
            else:
                val = text[indexes[index][0]:indexes[index][1]]
            res[key] = {"text": val, "type": part["type"], "part_id": part_index}
    return res


def upload_preview_file_to_minio(original_file_path: str, preview_file_path: str):
    if (
            os.path.basename(original_file_path).split(".")[0]
            != os.path.basename(preview_file_path).split(".")[0]
    ):
        logger.error(
            f"Original and preview file paths do not match: {original_file_path} vs {preview_file_path}"
        )

    minio_client = get_minio_storage_sync()
    object_name = KnowledgeUtils.get_tmp_preview_file_object_name(original_file_path)
    with open(preview_file_path, "rb") as file_obj:
        # Upload preview file tominio
        minio_client.put_object_tmp_sync(
            object_name=object_name, file=file_obj.read()
        )
    return object_name


async def async_upload_preview_file_to_minio(
        original_file_path: str, preview_file_path: str
):
    if (
            os.path.basename(original_file_path).split(".")[0]
            != os.path.basename(preview_file_path).split(".")[0]
    ):
        logger.error(
            f"Original and preview file paths do not match: {original_file_path} vs {preview_file_path}"
        )

    minio_client = await get_minio_storage()
    object_name = KnowledgeUtils.get_tmp_preview_file_object_name(original_file_path)
    async with aiofiles.open(preview_file_path, "rb") as file_obj:
        # Upload preview file tominio
        await minio_client.put_object_tmp(
            object_name=object_name, file=await file_obj.read()
        )
    return object_name


def parse_document_title(title: str) -> str:
    """
    Parse document titles, removing special characters and extra spaces
    :param title: Original title
    :return: Post-processing title
    """
    # Removing the Thinking Model'sthinkChange Content
    title = re.sub("<think>.*</think>", "", title, flags=re.S).strip()

    # If there is amd The code fast marker removes the code block marker
    if final_title := extract_code_blocks(title):
        title = "\n".join(final_title)
    return title


def _metadata_source_offset(value: Any) -> int:
    return value if isinstance(value, int) else -1


def _metadata_text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _metadata_score(value: Any) -> int:
    return value if isinstance(value, int) else 100


def _normalize_vector_metadata(metadata: Metadata):
    metadata.source_start = _metadata_source_offset(metadata.source_start)
    metadata.source_end = _metadata_source_offset(metadata.source_end)
    metadata.overlap_context = _metadata_text(metadata.overlap_context)
    metadata.doc_title = _metadata_text(metadata.doc_title)
    metadata.sub_document = _metadata_text(metadata.sub_document)
    metadata.section_path = _metadata_text(metadata.section_path)
    metadata.chunk_type = _metadata_text(metadata.chunk_type)
    metadata.page_start = _metadata_source_offset(metadata.page_start)
    metadata.page_end = _metadata_source_offset(metadata.page_end)
    metadata.table_name = _metadata_text(metadata.table_name)
    metadata.row_range = _metadata_text(metadata.row_range)
    metadata.quality_flags = _metadata_text(metadata.quality_flags)
    metadata.quality_score = _metadata_score(metadata.quality_score)
    metadata.parent_start = _metadata_source_offset(metadata.parent_start)
    metadata.parent_end = _metadata_source_offset(metadata.parent_end)


def _build_fixed_text_splitter(
        separator: Optional[List[str]],
        separator_rule: Optional[List[str]],
        chunk_size: int,
        chunk_overlap: int,
) -> ElemCharacterTextSplitter:
    return ElemCharacterTextSplitter(
        separators=separator,
        separator_rule=separator_rule,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        is_separator_regex=True,
    )


def _parse_bool_env(value: str) -> Optional[bool]:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return None


def _knowledge_chunk_log_enabled() -> bool:
    env_value = os.getenv("BISHENG_KNOWLEDGE_CHUNK_LOG")
    if env_value is not None:
        parsed = _parse_bool_env(env_value)
        if parsed is not None:
            return parsed
    try:
        return bool(getattr(settings.get_knowledge(), "chunk_log_enabled", False))
    except Exception as exc:
        logger.warning("knowledge_chunk_log_config_read_failed error={}", exc)
        return False


def _log_knowledge_chunk_previews(documents: List[Document], strategy: str):
    if not _knowledge_chunk_log_enabled():
        return
    for index, doc in enumerate(documents):
        text = doc.page_content or ""
        logger.info(
            "knowledge_chunk_result strategy={} index={} size={} source_start={} source_end={} content=\n{}",
            strategy,
            index,
            len(text),
            doc.metadata.get("source_start"),
            doc.metadata.get("source_end"),
            text,
        )


def _get_chunking_embedding_model(invoke_user_id: int) -> Embeddings:
    knowledge_llm = LLMService.get_knowledge_llm()
    if not knowledge_llm or not knowledge_llm.embedding_model_id:
        raise EmbeddingChunkingError("knowledge embedding model is not configured")
    return LLMService.get_bisheng_knowledge_embedding_sync(
        invoke_user_id=invoke_user_id,
        model_id=int(knowledge_llm.embedding_model_id),
    )


def _is_markdown_table_row(line: str) -> bool:
    return bool(re.match(r'^\s*\|.*\|\s*$', line))


def _is_markdown_table_separator_row(line: str) -> bool:
    return bool(
        _is_markdown_table_row(line)
        and re.match(r'^\s*\|[\s:|-]+\|\s*$', line)
        and re.search(r'-{2,}', line)
    )


MEANINGLESS_CHAR_RE = re.compile(
    r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F'
    r'\u200B-\u200F\u202A-\u202E\u2060-\u206F'
    r'\uFEFF\uFFFC\uFFFD'
    r'\uE000-\uF8FF]'
)
SPACE_CHAR_RE = re.compile(r'[\t\u00A0\u1680\u180E\u2000-\u200A\u202F\u205F\u3000]+')
DECORATIVE_LINE_RE = re.compile(r'^[\s\-_=~*·•◆◇■□●○●▪▫▁▂▃▄▅▆▇█]+$')
PAGE_BOUNDARY_LINE_RE = re.compile(
    r'^(?:-{0,5}\s*page\s+\d{1,4}\s*-{0,5}|第\s*\d{1,4}\s*页)$',
    re.I,
)


def _is_cjk_char(char: str) -> bool:
    return bool(re.match(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]', char))


def _first_visible_char(text: str) -> str:
    stripped = text.strip()
    return stripped[0] if stripped else ""


def _last_visible_char(text: str) -> str:
    stripped = text.strip()
    return stripped[-1] if stripped else ""


def _is_protected_short_heading_join(prev_line: str, next_line: str) -> bool:
    return prev_line.strip() + next_line.strip() in {"目录", "附录"}


def _clean_document_line(line: str) -> str:
    line = MEANINGLESS_CHAR_RE.sub("", line)
    line = SPACE_CHAR_RE.sub(" ", line)
    line = line.rstrip()
    stripped = line.strip()
    if not stripped:
        return ""
    if PAGE_BOUNDARY_LINE_RE.fullmatch(stripped):
        return ""
    if len(stripped) >= 3 and DECORATIVE_LINE_RE.fullmatch(stripped):
        return ""
    return line


def _clean_document_text_before_chunking(text: str) -> str:
    if not text:
        return ""

    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = [_clean_document_line(line) for line in raw_lines]
    result = []
    blank_count = 0

    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            blank_count += 1
            if result and result[-1] != "\n\n":
                result.append("\n\n")
            continue

        blank_count = 0
        if not result:
            result.append(line)
            continue

        prev_text = "".join(result).rstrip("\n")
        prev_line = prev_text.split("\n")[-1] if prev_text else ""
        prev_char = _last_visible_char(prev_line)
        next_char = _first_visible_char(line)
        prev_is_table = _is_markdown_table_row(prev_line)
        current_is_table = _is_markdown_table_row(line)
        should_merge_single_cjk_newline = (
            result[-1] != "\n\n"
            and blank_count == 0
            and not prev_is_table
            and not current_is_table
            and _is_cjk_char(prev_char)
            and _is_cjk_char(next_char)
            and not _is_protected_short_heading_join(prev_line, line)
        )
        if should_merge_single_cjk_newline:
            result.append(line.lstrip())
        else:
            if result[-1] != "\n\n":
                result.append("\n")
            result.append(line)

    cleaned = "".join(result).strip()
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
    return cleaned


def _append_metadata_quality_flag(metadata: dict, flag: str) -> dict:
    quality_flags = [one for one in (metadata.get("quality_flags") or "").split(",") if one]
    if flag not in quality_flags:
        quality_flags.append(flag)
    metadata["quality_flags"] = ",".join(quality_flags)
    return metadata


def _clean_documents_before_chunking(documents: List[Document]) -> List[Document]:
    cleaned_documents = []
    for doc in documents:
        content = doc.page_content or ""
        cleaned_content = _clean_document_text_before_chunking(content)
        if cleaned_content == content:
            cleaned_documents.append(doc)
            continue
        metadata = _append_metadata_quality_flag(dict(doc.metadata), "text_cleaned")
        cleaned_documents.append(Document(page_content=cleaned_content, metadata=metadata))
    return cleaned_documents


TABLE_TITLE_NUMBERED_RE = re.compile(
    r'^('
    r'(?:附?表)\s*[0-9一二三四五六七八九十百]+'
    r'(?:\s*[-－—–.．、]\s*[0-9一二三四五六七八九十百]+)*'
    r'|(?:Table|Tab\.)\s*\d+(?:\.\d+)*'
    r')(\s*[:：.．、\-－—–]?\s*\S.*)?$',
    re.I,
)
TABLE_TITLE_KEYWORD_RE = re.compile(
    r'(表|清单|名单|名录|统计|明细|汇总|汇编|对照|对比|指标|参数|列表|目录|刊物|出版社)'
)
TABLE_UNIT_RE = re.compile(
    r'^(单位|计量单位|金额单位|币种|Unit|Units)\s*[:：].+',
    re.I,
)
TABLE_NOTE_HEADER_RE = re.compile(r'^(注|备注|说明|注释|Note|Notes)\s*[:：]\s*(.*)$', re.I)
TABLE_NOTE_ITEM_RE = re.compile(
    r'^(?:[①②③④⑤⑥⑦⑧⑨⑩]|[(（]?\d+[)）.．、]|[(（]?[一二三四五六七八九十]+[)）.．、])'
)
SECTION_HEADING_RE = re.compile(
    r'^(?:第[一二三四五六七八九十百]+[章节条]|[一二三四五六七八九十百]+[、.．]|[0-9]+[.．、])\s*\S+'
)
TABLE_TITLE_EXCLUDE_RE = re.compile(
    r'(如下|如下表|见下表|见表|如下所示|如下图|下表|上表)\s*[:：。；;]?$'
)
MARKDOWN_INLINE_WRAPPER_RE = re.compile(
    r'^(\s*)(?:[*_]{1,3}|`+)(.*?)(?:[*_]{1,3}|`+)(\s*)$'
)


def _last_nonempty_lines(text: str, limit: int = 8) -> List[str]:
    lines = []
    for line in reversed(text.splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        lines.append(stripped)
        if len(lines) >= limit:
            break
    return list(reversed(lines))


def _is_table_unit_line(line: str) -> bool:
    return bool(TABLE_UNIT_RE.match(_clean_markdown_inline_text(line)))


def _clean_markdown_inline_text(line: str) -> str:
    text = line.strip()
    text = re.sub(r'\s*\\+$', '', text).strip()
    # Pandoc often emits Word captions as "**表1.标题**"; strip common inline
    # Markdown wrappers before applying table-title heuristics.
    while True:
        match = MARKDOWN_INLINE_WRAPPER_RE.match(text)
        if not match:
            break
        text = match.group(2).strip()
    text = re.sub(r'\\([\\`*_{}\[\]()#+\-.!|])', r'\1', text)
    text = re.sub(r'[\s*\\]+$', '', text)
    return text.strip()


def _is_table_title_line(line: str, fallback: bool = False) -> bool:
    stripped = _clean_markdown_inline_text(line)
    if not stripped or len(stripped) > 160 or _is_markdown_table_row(stripped):
        return False
    if TABLE_TITLE_EXCLUDE_RE.search(stripped):
        return False
    if TABLE_TITLE_NUMBERED_RE.match(stripped):
        return True
    if fallback and len(stripped) <= 80:
        if stripped.endswith(("。", "！", "？", "；", ";")):
            return False
        return bool(TABLE_TITLE_KEYWORD_RE.search(stripped))
    return False


def _infer_markdown_table_name(prefix: str) -> str:
    lines = _last_nonempty_lines(prefix)
    if not lines:
        return ""

    trailing_units = []
    while lines and _is_table_unit_line(lines[-1]):
        trailing_units.insert(0, _clean_markdown_inline_text(lines.pop()))

    for line in reversed(lines):
        if _is_table_title_line(line):
            return "\n".join([_clean_markdown_inline_text(line)] + trailing_units)

    if lines and _is_table_title_line(lines[-1], fallback=True):
        return "\n".join([_clean_markdown_inline_text(lines[-1])] + trailing_units)
    return ""


def _table_title_start_line(lines: List[str], min_line: int, table_start: int) -> int:
    cursor = table_start - 1
    while cursor >= min_line and not lines[cursor].strip():
        cursor -= 1

    while cursor >= min_line and _is_table_unit_line(lines[cursor].strip()):
        cursor -= 1

    if cursor >= min_line and _is_table_title_line(lines[cursor].strip(), fallback=True):
        return cursor
    return table_start


def _table_note_end_line(lines: List[str], table_end: int) -> int:
    cursor = table_end
    while cursor < len(lines) and not lines[cursor].strip():
        cursor += 1

    if cursor >= len(lines):
        return table_end

    header_match = TABLE_NOTE_HEADER_RE.match(_clean_markdown_inline_text(lines[cursor]))
    if not header_match:
        return table_end

    note_header = header_match.group(1)
    allow_numbered_items = not header_match.group(2).strip()
    allow_plain_numbered_items = allow_numbered_items and note_header in {"说明", "备注"}
    cursor += 1
    while cursor < len(lines):
        stripped = _clean_markdown_inline_text(lines[cursor])
        if not stripped:
            cursor += 1
            continue
        if _is_markdown_table_row(stripped) or _is_table_title_line(stripped, fallback=True):
            break
        if not allow_numbered_items and TABLE_NOTE_ITEM_RE.match(stripped):
            break
        if not allow_numbered_items and SECTION_HEADING_RE.match(stripped):
            break
        if allow_numbered_items and SECTION_HEADING_RE.match(stripped) and not TABLE_NOTE_ITEM_RE.match(stripped):
            break
        if allow_numbered_items and not allow_plain_numbered_items and SECTION_HEADING_RE.match(stripped):
            break
        if allow_numbered_items and not TABLE_NOTE_ITEM_RE.match(stripped):
            break
        cursor += 1

    return cursor


def _table_title_prefix(metadata: dict) -> str:
    table_name = str(metadata.get("table_name") or "").strip()
    if not table_name:
        return ""
    return f"表格标题：{table_name}\n"


def _with_table_title(content: str, metadata: dict) -> str:
    title_prefix = _table_title_prefix(metadata)
    if not title_prefix:
        return content
    if content.lstrip().startswith(title_prefix.strip()):
        return content
    return f"{title_prefix}{content}"


def _is_table_document(doc: Document) -> bool:
    """Check if document represents a table based on metadata or content."""
    if doc.metadata.get("table_name"):
        return True
    types = doc.metadata.get("types")
    if types and isinstance(types, (list, tuple)) and len(types) > 0:
        from collections import Counter
        most_common = Counter(types).most_common(1)
        if (
                most_common
                and most_common[0][0] == "Table"
                and most_common[0][1] == len(types)
        ):
            return True

    # Detect standalone Markdown table documents.  A docx converted to Markdown is
    # often loaded as one large document, so a single table inside mixed content
    # must not make the whole document bypass normal chunking.
    content = doc.page_content or ""
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    if not lines:
        return False

    table_rows = [line for line in lines if _is_markdown_table_row(line)]
    has_table_separator = any(_is_markdown_table_separator_row(line) for line in table_rows)
    if has_table_separator and len(table_rows) == len(lines):
        return True
    return False


def _split_mixed_markdown_table_document(
        doc: Document,
) -> tuple[List[Document], List[Document]]:
    content = doc.page_content or ""
    lines = content.splitlines(keepends=True)
    if not lines:
        return [doc], []

    line_starts = []
    cursor = 0
    for line in lines:
        line_starts.append(cursor)
        cursor += len(line)
    line_starts.append(cursor)

    text_docs = []
    table_docs = []
    text_start = 0
    text_start_line = 0
    index = 0
    while index < len(lines):
        if not _is_markdown_table_row(lines[index].strip()):
            index += 1
            continue

        table_start = index
        has_separator = False
        while index < len(lines) and _is_markdown_table_row(lines[index].strip()):
            if _is_markdown_table_separator_row(lines[index].strip()):
                has_separator = True
            index += 1

        if not has_separator or index - table_start < 2:
            continue

        title_start = _table_title_start_line(lines, text_start_line, table_start)
        start_offset = line_starts[table_start]
        title_start_offset = line_starts[title_start]
        table_end_offset = line_starts[index]
        note_end = _table_note_end_line(lines, index)
        end_offset = line_starts[note_end]
        prefix = content[text_start:title_start_offset].strip()
        title_text = content[title_start_offset:start_offset].strip()
        if prefix:
            metadata = dict(doc.metadata)
            metadata["source_start"] = text_start
            metadata["source_end"] = title_start_offset
            text_docs.append(Document(page_content=prefix, metadata=metadata))

        table_text = content[start_offset:table_end_offset].strip()
        note_text = content[table_end_offset:end_offset].strip()
        if table_text and note_text:
            table_text = f"{table_text}\n\n{note_text}"
        if table_text:
            metadata = dict(doc.metadata)
            metadata["chunk_type"] = "Table"
            metadata["source_start"] = title_start_offset
            metadata["source_end"] = end_offset
            table_name = _infer_markdown_table_name(title_text) or _infer_markdown_table_name(prefix)
            if table_name and not metadata.get("table_name"):
                metadata["table_name"] = table_name
            table_docs.append(Document(page_content=table_text, metadata=metadata))
        text_start = end_offset
        text_start_line = note_end
        index = note_end

    suffix = content[text_start:].strip()
    if suffix:
        metadata = dict(doc.metadata)
        metadata["source_start"] = text_start
        metadata["source_end"] = len(content)
        text_docs.append(Document(page_content=suffix, metadata=metadata))

    if not table_docs:
        return [doc], []
    return text_docs, table_docs


def _split_table_documents(table_docs: List[Document], max_chunk_size: int) -> List[Document]:
    """Split table documents, keeping tables together unless they exceed the hard limit."""
    chunks = []
    for doc in table_docs:
        metadata = dict(doc.metadata)
        metadata["chunk_type"] = "Table"
        content = doc.page_content or ""
        content_with_title = _with_table_title(content, metadata)
        if len(content_with_title) <= max_chunk_size:
            chunks.append(Document(page_content=content_with_title, metadata=metadata))
            continue

        lines = content.splitlines(keepends=True)
        header_lines = []
        data_start = 0
        for index, line in enumerate(lines[:2]):
            if re.match(r'^\s*\|.*\|\s*$', line):
                header_lines.append(line)
                data_start = index + 1

        title_lines = [_table_title_prefix(metadata)] if _table_title_prefix(metadata) else []
        current_lines = title_lines + header_lines.copy()
        current_len = sum(len(line) for line in current_lines)
        row_start = 1
        for row_index, line in enumerate(lines[data_start:], start=1):
            if current_lines and current_len + len(line) > max_chunk_size:
                chunk_metadata = dict(metadata)
                chunk_metadata["row_range"] = f"{row_start}-{row_index - 1}"
                chunks.append(
                    Document(page_content="".join(current_lines), metadata=chunk_metadata)
                )
                current_lines = title_lines + header_lines.copy()
                current_len = sum(len(item) for item in current_lines)
                row_start = row_index

            current_lines.append(line)
            current_len += len(line)

        if current_lines:
            chunk_metadata = dict(metadata)
            chunk_metadata["row_range"] = f"{row_start}-{max(row_start, row_index)}" if lines[data_start:] else ""
            chunks.append(Document(page_content="".join(current_lines), metadata=chunk_metadata))
    return chunks


def _with_inferred_table_name(doc: Document, context_text: str) -> Document:
    if doc.metadata.get("table_name"):
        return doc
    table_name = _infer_markdown_table_name(context_text)
    if not table_name:
        return doc
    metadata = dict(doc.metadata)
    metadata["table_name"] = table_name
    return Document(page_content=doc.page_content, metadata=metadata)


def _split_table_aware_documents(
        documents: List[Document],
) -> tuple[List[Document], List[Document]]:
    table_docs = []
    text_docs = []
    title_context = ""

    for doc in documents:
        if _is_table_document(doc):
            table_docs.append(_with_inferred_table_name(doc, title_context))
            title_context = ""
            continue

        split_text_docs, split_table_docs = _split_mixed_markdown_table_document(doc)
        for table_doc in split_table_docs:
            table_docs.append(_with_inferred_table_name(table_doc, title_context))
        text_docs.extend(split_text_docs)
        if split_text_docs:
            title_context = split_text_docs[-1].page_content or ""
        elif not split_table_docs:
            title_context = doc.page_content or ""
        else:
            title_context = ""

    return text_docs, table_docs


def _dedupe_separators(separators: List[str]) -> List[str]:
    result = []
    for separator in separators:
        if separator not in result:
            result.append(separator)
    return result


def _build_rescue_text_splitter(
        separator: Optional[List[str]],
        chunk_size: int,
        chunk_overlap: int,
        max_chunk_size: int,
) -> ElemCharacterTextSplitter:
    rescue_separators = _dedupe_separators(
        (separator or ["\n\n", "\n"])
        + ["。", "！", "？", "；", ";", "，", ",", " ", ""]
    )
    rescue_chunk_size = min(chunk_size or 600, max_chunk_size)
    rescue_chunk_overlap = min(chunk_overlap or 0, max(0, rescue_chunk_size - 1))
    return ElemCharacterTextSplitter(
        separators=rescue_separators,
        separator_rule=["after" for _ in rescue_separators],
        chunk_size=rescue_chunk_size,
        chunk_overlap=rescue_chunk_overlap,
        is_separator_regex=True,
    )


def _split_oversized_documents(
        documents: List[Document],
        separator: Optional[List[str]],
        chunk_size: int,
        chunk_overlap: int,
        max_chunk_size: int = KNOWLEDGE_MAX_CHUNK_SIZE,
        special_max_chunk_size: int = KNOWLEDGE_MAX_CHUNK_SIZE,
) -> List[Document]:
    if not documents:
        return documents

    result = []
    rescue_splitters = {}
    for doc in documents:
        content = doc.page_content or ""
        doc_max_chunk_size = _metadata_max_chunk_size(doc.metadata, special_max_chunk_size)
        if len(content) <= doc_max_chunk_size:
            result.append(doc)
            continue

        if doc_max_chunk_size not in rescue_splitters:
            rescue_splitters[doc_max_chunk_size] = _build_rescue_text_splitter(
                separator, doc_max_chunk_size, chunk_overlap, doc_max_chunk_size
            )
        rescue_splitter = rescue_splitters[doc_max_chunk_size]
        rescued_docs = rescue_splitter.split_documents([doc])
        for rescued_doc in rescued_docs:
            rescued_content = rescued_doc.page_content or ""
            rescued_max_chunk_size = _metadata_max_chunk_size(
                rescued_doc.metadata, special_max_chunk_size
            )
            if len(rescued_content) <= rescued_max_chunk_size:
                result.append(rescued_doc)
                continue

            logger.warning(
                "knowledge_chunk_rescue_force_split chunk_len={} max_chunk_size={}",
                len(rescued_content),
                rescued_max_chunk_size,
            )
            for start in range(0, len(rescued_content), rescued_max_chunk_size):
                metadata = dict(rescued_doc.metadata)
                metadata["parent_start"] = start
                metadata["parent_end"] = min(
                    start + rescued_max_chunk_size, len(rescued_content)
                )
                result.append(
                    Document(
                        page_content=rescued_content[start:start + rescued_max_chunk_size],
                        metadata=metadata,
                    )
                )
    return result


def _merge_document_group(documents: List[Document]) -> Document:
    content = "\n\n".join(doc.page_content or "" for doc in documents if doc.page_content)
    metadata = dict(documents[0].metadata)

    starts = [
        doc.metadata.get("source_start")
        for doc in documents
        if isinstance(doc.metadata.get("source_start"), int)
    ]
    ends = [
        doc.metadata.get("source_end")
        for doc in documents
        if isinstance(doc.metadata.get("source_end"), int)
    ]
    if starts:
        metadata["source_start"] = min(starts)
    if ends:
        metadata["source_end"] = max(ends)

    chunk_types = {
        doc.metadata.get("chunk_type")
        for doc in documents
        if doc.metadata.get("chunk_type")
    }
    if len(chunk_types) == 1:
        metadata["chunk_type"] = next(iter(chunk_types))
    elif len(chunk_types) > 1:
        metadata["chunk_type"] = "mixed"

    return Document(page_content=content, metadata=metadata)


def _merge_small_documents(
        documents: List[Document],
        min_chunk_size: int = KNOWLEDGE_MIN_CHUNK_SIZE,
        max_chunk_size: int = KNOWLEDGE_MERGED_CHUNK_MAX_SIZE,
) -> List[Document]:
    if not documents:
        return documents

    result = []
    buffer = []
    buffer_len = 0

    for doc in documents:
        content_len = len(doc.page_content or "")
        if content_len == 0:
            continue

        if doc.metadata.get("chunk_type") in {"toc", "Table"}:
            if buffer:
                result.append(_merge_document_group(buffer))
                buffer = []
                buffer_len = 0
            result.append(doc)
            continue

        if content_len < min_chunk_size:
            if buffer and buffer_len + content_len > max_chunk_size:
                result.append(_merge_document_group(buffer))
                buffer = []
                buffer_len = 0
            buffer.append(doc)
            buffer_len += content_len
            if buffer_len >= min_chunk_size:
                result.append(_merge_document_group(buffer))
                buffer = []
                buffer_len = 0
            continue

        if buffer:
            if buffer_len + content_len <= max_chunk_size:
                result.append(_merge_document_group(buffer + [doc]))
            else:
                result.append(_merge_document_group(buffer))
                result.append(doc)
            buffer = []
            buffer_len = 0
        else:
            result.append(doc)

    if buffer:
        if (
                result
                and result[-1].metadata.get("chunk_type") != "Table"
                and len(result[-1].page_content or "") + buffer_len <= max_chunk_size
        ):
            previous = result.pop()
            result.append(_merge_document_group([previous] + buffer))
        else:
            result.append(_merge_document_group(buffer))

    return result


def _sort_documents_by_source_start(documents: List[Document]) -> List[Document]:
    return [
        doc for _, doc in sorted(
            enumerate(documents),
            key=lambda item: (
                item[1].metadata.get("source_start")
                if isinstance(item[1].metadata.get("source_start"), int)
                else float("inf"),
                item[0],
            ),
        )
    ]


def _finalize_split_documents(
        documents: List[Document],
        separator: Optional[List[str]],
        chunk_size: int,
        chunk_overlap: int,
        semantic_max_chunk_size: int,
) -> List[Document]:
    special_max_chunk_size = _special_chunk_max_size(semantic_max_chunk_size)
    sized_documents = _split_oversized_documents(
        _sort_documents_by_source_start(documents),
        separator,
        chunk_size,
        chunk_overlap,
        special_max_chunk_size=special_max_chunk_size,
    )
    merged_documents = _merge_small_documents(sized_documents)
    return _split_oversized_documents(
        merged_documents,
        separator,
        chunk_size,
        chunk_overlap,
        special_max_chunk_size=special_max_chunk_size,
    )


def _split_documents_by_strategy(
        invoke_user_id: int,
        documents: List[Document],
        separator: Optional[List[str]],
        separator_rule: Optional[List[str]],
        chunk_size: int,
        chunk_overlap: int,
        chunking_strategy: int,
        semantic_min_chunk_size: int,
        semantic_max_chunk_size: int,
        semantic_chunk_overlap: int,
        semantic_max_chars_per_request: int,
        similarity_threshold: Optional[float] = None,
        clean_text_after_table_extraction: bool = False,
) -> tuple[List[Document], str]:
    # Table-aware preprocessing: extract and split table documents independently
    text_docs, table_docs = _split_table_aware_documents(documents)
    if clean_text_after_table_extraction:
        text_docs = _clean_documents_before_chunking(text_docs)
    table_chunks = _split_table_documents(
        table_docs,
        max_chunk_size=_special_chunk_max_size(semantic_max_chunk_size),
    )

    if not text_docs:
        return _finalize_split_documents(
            table_chunks, separator, chunk_size, chunk_overlap, semantic_max_chunk_size
        ), ""

    fixed_splitter = _build_fixed_text_splitter(separator, separator_rule, chunk_size, chunk_overlap)
    if chunking_strategy == 1:
        fixed_documents = fixed_splitter.split_documents(text_docs)
        _log_knowledge_chunk_previews(fixed_documents, "fixed")
        return _finalize_split_documents(
            table_chunks + fixed_documents,
            separator,
            chunk_size,
            chunk_overlap,
            semantic_max_chunk_size,
        ), ""

    if chunking_strategy == 2:
        try:
            embeddings = _get_chunking_embedding_model(invoke_user_id)
            threshold = _normalize_similarity_threshold(similarity_threshold)
            embedding_splitter = EmbeddingChunkingStrategy(
                embeddings=embeddings,
                min_chunk_size=semantic_min_chunk_size,
                max_chunk_size=_special_chunk_max_size(semantic_max_chunk_size),
                similarity_threshold=threshold,
                chunk_overlap=semantic_chunk_overlap,
            )
            embedding_documents = embedding_splitter.split_documents(text_docs)
            _log_knowledge_chunk_previews(embedding_documents, "embedding")
            return _finalize_split_documents(
                table_chunks + embedding_documents,
                separator,
                chunk_size,
                chunk_overlap,
                semantic_max_chunk_size,
            ), ""
        except Exception as exc:
            logger.warning("embedding_chunking_failed fallback=fixed error={}", exc)
            warning = f"语义切分失败，已降级为固定切分：{str(exc)}"
            fixed_documents = fixed_splitter.split_documents(text_docs)
            _log_knowledge_chunk_previews(fixed_documents, "fixed_fallback")
            return _finalize_split_documents(
                table_chunks + fixed_documents,
                separator,
                chunk_size,
                chunk_overlap,
                semantic_max_chunk_size,
            ), warning

    fixed_documents = fixed_splitter.split_documents(text_docs)
    _log_knowledge_chunk_previews(fixed_documents, "fixed")
    return _finalize_split_documents(
        table_chunks + fixed_documents,
        separator,
        chunk_size,
        chunk_overlap,
        semantic_max_chunk_size,
    ), ""


async def _async_split_documents_by_strategy(
        invoke_user_id: int,
        documents: List[Document],
        separator: Optional[List[str]],
        separator_rule: Optional[List[str]],
        chunk_size: int,
        chunk_overlap: int,
        chunking_strategy: int,
        semantic_min_chunk_size: int,
        semantic_max_chunk_size: int,
        semantic_chunk_overlap: int,
        semantic_max_chars_per_request: int,
        similarity_threshold: Optional[float] = None,
        clean_text_after_table_extraction: bool = False,
) -> tuple[List[Document], str]:
    # Table-aware preprocessing: extract and split table documents independently
    text_docs, table_docs = _split_table_aware_documents(documents)
    if clean_text_after_table_extraction:
        text_docs = _clean_documents_before_chunking(text_docs)
    table_chunks = _split_table_documents(
        table_docs,
        max_chunk_size=_special_chunk_max_size(semantic_max_chunk_size),
    )

    if not text_docs:
        return _finalize_split_documents(
            table_chunks, separator, chunk_size, chunk_overlap, semantic_max_chunk_size
        ), ""

    fixed_splitter = _build_fixed_text_splitter(separator, separator_rule, chunk_size, chunk_overlap)
    if chunking_strategy == 1:
        fixed_documents = fixed_splitter.split_documents(text_docs)
        _log_knowledge_chunk_previews(fixed_documents, "fixed")
        return _finalize_split_documents(
            table_chunks + fixed_documents,
            separator,
            chunk_size,
            chunk_overlap,
            semantic_max_chunk_size,
        ), ""

    if chunking_strategy == 2:
        try:
            embeddings = _get_chunking_embedding_model(invoke_user_id)
            threshold = _normalize_similarity_threshold(similarity_threshold)
            embedding_splitter = EmbeddingChunkingStrategy(
                embeddings=embeddings,
                min_chunk_size=semantic_min_chunk_size,
                max_chunk_size=_special_chunk_max_size(semantic_max_chunk_size),
                similarity_threshold=threshold,
                chunk_overlap=semantic_chunk_overlap,
            )
            embedding_documents = await embedding_splitter.async_split_documents(text_docs)
            _log_knowledge_chunk_previews(embedding_documents, "embedding")
            return _finalize_split_documents(
                table_chunks + embedding_documents,
                separator,
                chunk_size,
                chunk_overlap,
                semantic_max_chunk_size,
            ), ""
        except Exception as exc:
            logger.warning("embedding_chunking_failed fallback=fixed error={}", exc)
            warning = f"语义切分失败，已降级为固定切分：{str(exc)}"
            fixed_documents = fixed_splitter.split_documents(text_docs)
            _log_knowledge_chunk_previews(fixed_documents, "fixed_fallback")
            return _finalize_split_documents(
                table_chunks + fixed_documents,
                separator,
                chunk_size,
                chunk_overlap,
                semantic_max_chunk_size,
            ), warning

    fixed_documents = fixed_splitter.split_documents(text_docs)
    _log_knowledge_chunk_previews(fixed_documents, "fixed")
    return _finalize_split_documents(
        table_chunks + fixed_documents,
        separator,
        chunk_size,
        chunk_overlap,
        semantic_max_chunk_size,
    ), ""


def _legacy_read_chunk_text(
        invoke_user_id: int,
        input_file: str,
        file_name: str,
        separator: Optional[List[str]],
        separator_rule: Optional[List[str]],
        chunk_size: int,
        chunk_overlap: int,
        knowledge_id: Optional[int] = None,
        retain_images: int = 1,
        enable_formula: int = 1,
        force_ocr: int = 1,
        filter_page_header_footer: int = 0,
        excel_rule: ExcelRule = None,
        no_summary: bool = False,
        chunking_strategy: int = 2,
        semantic_min_chunk_size: int = KNOWLEDGE_MIN_CHUNK_SIZE,
        semantic_max_chunk_size: int = 1200,
        semantic_chunk_overlap: int = 80,
        semantic_max_chars_per_request: int = 100000,
        similarity_threshold: Optional[float] = None,
        return_chunking_warning: bool = False,
        parse_only: bool = False,
        mineru_request_kwargs: Optional[dict] = None,
) -> (List[str], List[dict], str, Any):  # type: ignore
    """
    0：chunks text
    1：chunks metadata
    2：parse_type: etl4lm or un_etl4lm
    3: ocr bbox data: maybe None
    """
    # Gets the title of the document summaryllm
    semantic_min_chunk_size = _normalize_min_chunk_size(semantic_min_chunk_size)
    llm = None
    if not no_summary:
        try:
            llm = decide_knowledge_llm(invoke_user_id)
            knowledge_llm = LLMService.get_knowledge_llm()
        except Exception as e:
            if chunking_strategy != 2:
                logger.exception("knowledge_llm_error:")
                raise KnowledgeLLMError()
            logger.warning("knowledge_llm_error skip_summary_for_semantic_fallback error={}", e)
            llm = None
            knowledge_llm = None

    # Load document content
    logger.info(f"start_file_loader file_name={file_name}")
    parse_type = ParseType.UN_ETL4LM.value
    # excel File processing comes out separately
    partitions = []
    texts = []
    chunking_warning = ""
    knowledge_conf = settings.get_knowledge()
    etl_for_lm_url = knowledge_conf.etl4lm.url
    file_extension_name = file_name.split(".")[-1].lower()
    loaded_by_mineru = False
    local_loader_reason = "mineru_not_selected"

    if _should_use_mineru_loader(file_extension_name, knowledge_conf):
        local_loader_reason = "mineru_empty"
        if file_extension_name == "pdf" and is_pdf_damaged(input_file):
            raise KnowledgeFileDamagedError()
        mineru_file_name, mineru_input_file, use_mineru = _prepare_mineru_input_file(
            file_name,
            input_file,
            file_extension_name,
        )
        if use_mineru:
            parse_type = ParseType.MINERU.value
            try:
                documents, partitions, loader = _load_documents_with_mineru(
                    file_name=mineru_file_name,
                    input_file=mineru_input_file,
                    knowledge_id=knowledge_id,
                    mineru_settings=knowledge_conf.mineru,
                    request_kwargs_override=mineru_request_kwargs,
                )
            except KnowledgeFileEmptyError:
                parse_type = ParseType.UN_ETL4LM.value
                partitions = []
                logger.warning(
                    "mineru_parse_empty_fallback_local file_name={} input_file={}",
                    mineru_file_name,
                    mineru_input_file,
                )
            except Exception as e:
                raise EtlException(str(e)) from e
            else:
                loaded_by_mineru = True
                logger.info(
                    "file_loader_selected file_name={} loader=mineru",
                    mineru_file_name,
                )
            if loaded_by_mineru and loader.local_image_dir and retain_images == 1:
                put_images_to_minio(
                    local_image_dir=loader.local_image_dir,
                    knowledge_id=knowledge_id,
                    doc_id=loader.doc_id,
                )
                _replace_mineru_image_paths_in_documents(
                    documents=documents,
                    local_image_dir=loader.local_image_dir,
                    knowledge_id=knowledge_id,
                    doc_id=loader.doc_id,
                )
        else:
            local_loader_reason = "mineru_prepare_fallback"

    if not loaded_by_mineru:
        logger.info(
            "file_loader_selected file_name={} loader=local reason={}",
            file_name,
            local_loader_reason,
        )

    if not loaded_by_mineru and file_extension_name in ["xls", "xlsx", "csv"]:
        # set default values.
        if not excel_rule:
            excel_rule = ExcelRule()

        # convert excel contents to markdown
        md_files_path, local_image_dir, doc_id = convert_file_to_md(
            file_name=file_name,
            input_file_name=input_file,
            header_rows=[
                excel_rule.header_start_row - 1,  # convert to 0-based index
                excel_rule.header_end_row - 1,
            ],
            data_rows=excel_rule.slice_length,
            append_header=excel_rule.append_header,
            retain_images=bool(retain_images),
        )

        # skip following processes and return splited values.
        texts, documents = combine_multiple_md_files_to_raw_texts(path=md_files_path)

    elif not loaded_by_mineru and file_extension_name in ["doc", "docx", "html", "mhtml", "ppt", "pptx"]:
        use_markdown_loader = True

        if file_extension_name == "doc":
            # convert doc to docx
            input_file = convert_doc_to_docx(input_doc_path=input_file)
            if not input_file:
                raise Exception(
                    f"failed to convert {file_name} to docx, please check backend log"
                )
        elif file_extension_name == "ppt":
            converted_pptx = convert_ppt_to_pptx(input_path=input_file)
            if converted_pptx:
                input_file = converted_pptx
            else:
                logger.warning(
                    "convert_ppt_to_pptx_failed fallback=unstructured file_name={} input_file={}",
                    file_name,
                    input_file,
                )
                loader = UnstructuredPowerPointLoader(file_path=input_file)
                documents = loader.load()
                ppt_pdf_path = convert_ppt_to_pdf(input_path=input_file)
                if ppt_pdf_path:
                    upload_preview_file_to_minio(input_file, ppt_pdf_path)
                use_markdown_loader = False

        if use_markdown_loader:
            md_file_name, local_image_dir, doc_id = convert_file_to_md(
                file_name=file_name,
                input_file_name=input_file,
                knowledge_id=knowledge_id,
                retain_images=bool(retain_images),
            )

            if not md_file_name:
                raise Exception(f"failed to parse {file_name}, please check backend log")

            # save images to minio
            if local_image_dir and retain_images == 1:
                put_images_to_minio(
                    local_image_dir=local_image_dir,
                    knowledge_id=knowledge_id,
                    doc_id=doc_id,
                )
            # will bepptxSave as preview file to
            if file_extension_name in ["ppt", "pptx"]:
                ppt_pdf_path = convert_ppt_to_pdf(input_path=input_file)
                if ppt_pdf_path:
                    upload_preview_file_to_minio(input_file, ppt_pdf_path)
            elif file_extension_name == "doc":
                upload_preview_file_to_minio(
                    input_file.replace(".docx", ".doc"), input_file
                )

            # Handle it the same way you didmdDoc.
            loader = filetype_load_map["md"](file_path=md_file_name, encoding="utf-8")
            documents = loader.load()

    elif not loaded_by_mineru and file_extension_name in ["txt", "md"]:
        loader = filetype_load_map[file_extension_name](file_path=input_file, encoding="utf-8")
        documents = loader.load()
    elif not loaded_by_mineru:
        if etl_for_lm_url:
            if file_extension_name in ["pdf"]:
                # Determine if the document is damaged
                if is_pdf_damaged(input_file):
                    raise KnowledgeFileDamagedError()
            etl4lm_settings = knowledge_conf.etl4lm
            parse_type = ParseType.ETL4LM.value
            try:
                loader = Etl4lmLoader(
                    file_name,
                    input_file,
                    unstructured_api_url=etl4lm_settings.url,
                    ocr_sdk_url=etl4lm_settings.ocr_sdk_url,
                    force_ocr=bool(force_ocr),
                    enable_formular=bool(enable_formula),
                    timeout=etl4lm_settings.timeout,
                    filter_page_header_footer=bool(filter_page_header_footer),
                    knowledge_id=knowledge_id,
                )
                documents = loader.load()
            except Exception as e:
                raise EtlException(str(e)) from e
            partitions = loader.partitions
            partitions = parse_partitions(partitions)
        else:
            if file_extension_name in ['pdf']:
                md_file_name, local_image_dir, doc_id = convert_file_to_md(
                    file_name=file_name,
                    input_file_name=input_file,
                    knowledge_id=knowledge_id,
                    retain_images=bool(retain_images),
                )
                if not md_file_name: raise Exception(f"failed to parse {file_name}, please check backend log")

                # save images to minio
                if local_image_dir and retain_images == 1:
                    put_images_to_minio(
                        local_image_dir=local_image_dir,
                        knowledge_id=knowledge_id,
                        doc_id=doc_id,
                    )
                    # Handle it the same way you didmdDoc.
                loader = filetype_load_map["md"](file_path=md_file_name, encoding="utf-8")
                documents = loader.load()
            else:
                if file_extension_name not in filetype_load_map:
                    raise KnowledgeFileNotSupportedError()
                loader = filetype_load_map[file_extension_name](file_path=input_file)
                documents = loader.load()

    if parse_only:
        parse_documents = texts if file_extension_name in ["xls", "xlsx", "csv"] and not loaded_by_mineru else documents
        raw_texts, metadatas = _documents_to_raw_parse_result(parse_documents, file_name)
        logger.info(f"file_parse_only_over file_name=={file_name}")
        if return_chunking_warning:
            return raw_texts, metadatas, parse_type, partitions, chunking_warning
        return raw_texts, metadatas, parse_type, partitions

    logger.info(f"start_extract_title file_name={file_name}")
    if llm:
        t = time.time()
        for one in documents:
            # Configured correlationllmIf so, summarize the document
            title = extract_title(
                llm=llm,
                text=one.page_content,
                abstract_prompt=knowledge_llm.abstract_prompt,
            )
            # remove <think>.*</think> tag content
            one.metadata["title"] = parse_document_title(title)
        logger.info("file_extract_title=success timecost={}", time.time() - t)

    if file_extension_name in ["xls", "xlsx", "csv"] and not loaded_by_mineru:
        for one in texts:
            one.metadata["title"] = documents[0].metadata.get("title", "")
    else:
        if not loaded_by_mineru:
            documents = _clean_documents_before_chunking(documents)
        logger.info(f"start_split_text file_name={file_name}")
        texts, chunking_warning = _split_documents_by_strategy(
            invoke_user_id,
            documents,
            separator,
            separator_rule,
            chunk_size,
            chunk_overlap,
            chunking_strategy,
            semantic_min_chunk_size,
            semantic_max_chunk_size,
            semantic_chunk_overlap,
            semantic_max_chars_per_request,
            similarity_threshold,
            clean_text_after_table_extraction=loaded_by_mineru,
        )

    raw_texts = [t.page_content for t in texts]
    logger.info(f"start_process_metadata file_name={file_name}")
    metadatas = [

        Metadata(
            bbox=json.dumps({"chunk_bboxes": t.metadata.get("chunk_bboxes", "")}),
            page=(
                t.metadata["chunk_bboxes"][0].get("page")
                if t.metadata.get("chunk_bboxes", None)
                else t.metadata.get("page", 0)
            ),
            document_name=file_name,
            abstract=t.metadata.get("title", ""),
            chunk_index=t_index,
            source_start=_metadata_source_offset(t.metadata.get("source_start")),
            source_end=_metadata_source_offset(t.metadata.get("source_end")),
            overlap_context=_metadata_text(t.metadata.get("overlap_context")),
            doc_title=_metadata_text(t.metadata.get("doc_title")),
            sub_document=_metadata_text(t.metadata.get("sub_document")),
            section_path=_metadata_text(t.metadata.get("section_path")),
            chunk_type=_metadata_text(t.metadata.get("chunk_type")),
            page_start=_metadata_source_offset(t.metadata.get("page_start")),
            page_end=_metadata_source_offset(t.metadata.get("page_end")),
            table_name=_metadata_text(t.metadata.get("table_name")),
            row_range=_metadata_text(t.metadata.get("row_range")),
            quality_flags=_metadata_text(t.metadata.get("quality_flags")),
            quality_score=_metadata_score(t.metadata.get("quality_score")),
            parent_start=_metadata_source_offset(t.metadata.get("parent_start")),
            parent_end=_metadata_source_offset(t.metadata.get("parent_end")),
            user_metadata={}
        )
        for t_index, t in enumerate(texts)
    ]
    logger.info(f"file_chunk_over file_name=={file_name}")
    if return_chunking_warning:
        return raw_texts, metadatas, parse_type, partitions, chunking_warning
    return raw_texts, metadatas, parse_type, partitions


def _build_file_parse_request(
        invoke_user_id: int,
        input_file: str,
        file_name: str,
        separator: Optional[List[str]],
        separator_rule: Optional[List[str]],
        chunk_size: int,
        chunk_overlap: int,
        knowledge_id: Optional[int] = None,
        retain_images: int = 1,
        enable_formula: int = 1,
        force_ocr: int = 1,
        filter_page_header_footer: int = 0,
        excel_rule: ExcelRule = None,
        no_summary: bool = False,
        chunking_strategy: int = 2,
        semantic_min_chunk_size: int = KNOWLEDGE_MIN_CHUNK_SIZE,
        semantic_max_chunk_size: int = 1200,
        semantic_chunk_overlap: int = 80,
        semantic_max_chars_per_request: int = 100000,
        similarity_threshold: Optional[float] = None,
        parse_only: bool = False,
        mineru_request_kwargs: Optional[dict] = None,
):
    from bisheng.knowledge.rag.file_parse_pipeline import FileParseRequest

    return FileParseRequest(
        invoke_user_id=invoke_user_id,
        input_file=input_file,
        file_name=file_name,
        separator=separator,
        separator_rule=separator_rule,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        knowledge_id=knowledge_id,
        retain_images=retain_images,
        enable_formula=enable_formula,
        force_ocr=force_ocr,
        filter_page_header_footer=filter_page_header_footer,
        excel_rule=excel_rule,
        no_summary=no_summary,
        chunking_strategy=chunking_strategy,
        semantic_min_chunk_size=semantic_min_chunk_size,
        semantic_max_chunk_size=semantic_max_chunk_size,
        semantic_chunk_overlap=semantic_chunk_overlap,
        semantic_max_chars_per_request=semantic_max_chars_per_request,
        similarity_threshold=similarity_threshold,
        parse_only=parse_only,
        mineru_request_kwargs=mineru_request_kwargs,
    )


def read_chunk_text(
        invoke_user_id: int,
        input_file: str,
        file_name: str,
        separator: Optional[List[str]],
        separator_rule: Optional[List[str]],
        chunk_size: int,
        chunk_overlap: int,
        knowledge_id: Optional[int] = None,
        retain_images: int = 1,
        enable_formula: int = 1,
        force_ocr: int = 1,
        filter_page_header_footer: int = 0,
        excel_rule: ExcelRule = None,
        no_summary: bool = False,
        chunking_strategy: int = 2,
        semantic_min_chunk_size: int = KNOWLEDGE_MIN_CHUNK_SIZE,
        semantic_max_chunk_size: int = 1200,
        semantic_chunk_overlap: int = 80,
        semantic_max_chars_per_request: int = 100000,
        similarity_threshold: Optional[float] = None,
        return_chunking_warning: bool = False,
        mineru_request_kwargs: Optional[dict] = None,
) -> (List[str], List[dict], str, Any):  # type: ignore
    from bisheng.knowledge.rag.file_parse_pipeline import FileParsePipeline

    request = _build_file_parse_request(
        invoke_user_id,
        input_file,
        file_name,
        separator,
        separator_rule,
        chunk_size,
        chunk_overlap,
        knowledge_id=knowledge_id,
        retain_images=retain_images,
        enable_formula=enable_formula,
        force_ocr=force_ocr,
        filter_page_header_footer=filter_page_header_footer,
        excel_rule=excel_rule,
        no_summary=no_summary,
        chunking_strategy=chunking_strategy,
        semantic_min_chunk_size=semantic_min_chunk_size,
        semantic_max_chunk_size=semantic_max_chunk_size,
        semantic_chunk_overlap=semantic_chunk_overlap,
        semantic_max_chars_per_request=semantic_max_chars_per_request,
        similarity_threshold=similarity_threshold,
        mineru_request_kwargs=mineru_request_kwargs,
    )
    result = FileParsePipeline(request).run()
    if return_chunking_warning:
        return result.texts, result.metadatas, result.parse_type, result.partitions, result.chunking_warning
    return result.texts, result.metadatas, result.parse_type, result.partitions


async def _legacy_async_read_chunk_text(
        invoke_user_id: int,
        input_file: str,
        file_name: str,
        separator: Optional[List[str]],
        separator_rule: Optional[List[str]],
        chunk_size: int,
        chunk_overlap: int,
        knowledge_id: Optional[int] = None,
        retain_images: int = 1,
        enable_formula: int = 1,
        force_ocr: int = 1,
        filter_page_header_footer: int = 0,
        excel_rule: ExcelRule = None,
        no_summary: bool = False,
        chunking_strategy: int = 2,
        semantic_min_chunk_size: int = KNOWLEDGE_MIN_CHUNK_SIZE,
        semantic_max_chunk_size: int = 1200,
        semantic_chunk_overlap: int = 80,
        semantic_max_chars_per_request: int = 100000,
        similarity_threshold: Optional[float] = None,
        return_chunking_warning: bool = False,
        parse_only: bool = False,
        mineru_request_kwargs: Optional[dict] = None,
) -> (List[str], List[Metadata], str, Any):  # type: ignore
    """Asynchronous version of read_chunk_text"""
    semantic_min_chunk_size = _normalize_min_chunk_size(semantic_min_chunk_size)
    llm = None
    if not no_summary:
        try:
            llm = await async_decide_knowledge_llm(invoke_user_id)
            knowledge_llm = await LLMService.aget_knowledge_llm()
        except Exception as e:
            if chunking_strategy != 2:
                logger.exception("knowledge_llm_error:")
                raise Exception(
                    f"Documentation Knowledge Base Summary Model is no longer valid, please go to Model Management-Configure in System Model Settings.{str(e)}"
                )
            logger.warning("knowledge_llm_error skip_summary_for_semantic_fallback error={}", e)
            llm = None
            knowledge_llm = None

    # Load document content
    logger.info(f"start_file_loader file_name={file_name}")
    parse_type = ParseType.UN_ETL4LM.value
    # excel File processing comes out separately
    partitions = []
    texts = []
    chunking_warning = ""
    knowledge_conf = await settings.async_get_knowledge()
    etl_for_lm_url = knowledge_conf.etl4lm.url
    file_extension_name = file_name.split(".")[-1].lower()
    loaded_by_mineru = False
    local_loader_reason = "mineru_not_selected"

    if _should_use_mineru_loader(file_extension_name, knowledge_conf):
        local_loader_reason = "mineru_empty"
        if file_extension_name == "pdf" and is_pdf_damaged(input_file):
            raise Exception('The file is damaged.')
        mineru_file_name, mineru_input_file, use_mineru = await asyncio.to_thread(
            _prepare_mineru_input_file,
            file_name,
            input_file,
            file_extension_name,
        )
        if use_mineru:
            try:
                documents, partitions, loader = await _async_load_documents_with_mineru(
                    file_name=mineru_file_name,
                    input_file=mineru_input_file,
                    knowledge_id=knowledge_id,
                    mineru_settings=knowledge_conf.mineru,
                    request_kwargs_override=mineru_request_kwargs,
                )
            except KnowledgeFileEmptyError:
                logger.warning(
                    "mineru_parse_empty_fallback_local file_name={} input_file={}",
                    mineru_file_name,
                    mineru_input_file,
                )
            else:
                parse_type = ParseType.MINERU.value
                loaded_by_mineru = True
                logger.info(
                    "file_loader_selected file_name={} loader=mineru",
                    mineru_file_name,
                )
            if loaded_by_mineru and loader.local_image_dir and retain_images == 1:
                await async_images_to_minio(
                    local_image_dir=loader.local_image_dir,
                    knowledge_id=knowledge_id,
                    doc_id=loader.doc_id,
                )
                _replace_mineru_image_paths_in_documents(
                    documents=documents,
                    local_image_dir=loader.local_image_dir,
                    knowledge_id=knowledge_id,
                    doc_id=loader.doc_id,
                )
        else:
            local_loader_reason = "mineru_prepare_fallback"

    if not loaded_by_mineru:
        logger.info(
            "file_loader_selected file_name={} loader=local reason={}",
            file_name,
            local_loader_reason,
        )

    if not loaded_by_mineru and file_extension_name in ["xls", "xlsx", "csv"]:
        # set default values.
        if not excel_rule:
            excel_rule = ExcelRule()

        # convert excel contents to markdown
        md_files_path, local_image_dir, doc_id = await util.sync_func_to_async(convert_file_to_md)(
            file_name=file_name,
            input_file_name=input_file,
            header_rows=[
                excel_rule.header_start_row - 1,  # convert to 0-based index
                excel_rule.header_end_row - 1,
            ],
            data_rows=excel_rule.slice_length,
            append_header=excel_rule.append_header,
            retain_images=bool(retain_images),
        )

        # skip following processes and return splited values.
        texts, documents = await util.sync_func_to_async(combine_multiple_md_files_to_raw_texts)(path=md_files_path)

    elif not loaded_by_mineru and file_extension_name in ["doc", "docx", "html", "mhtml", "ppt", "pptx"]:
        use_markdown_loader = True

        if file_extension_name == "doc":
            # convert doc to docx
            input_file = await util.sync_func_to_async(convert_doc_to_docx)(input_doc_path=input_file)
            if not input_file:
                raise Exception(
                    f"failed to convert {file_name} to docx, please check backend log"
                )
        elif file_extension_name == "ppt":
            converted_pptx = await asyncio.to_thread(convert_ppt_to_pptx, input_path=input_file)
            if converted_pptx:
                input_file = converted_pptx
            else:
                logger.warning(
                    "convert_ppt_to_pptx_failed fallback=unstructured file_name={} input_file={}",
                    file_name,
                    input_file,
                )
                loader = UnstructuredPowerPointLoader(file_path=input_file)
                documents = await loader.aload()
                ppt_pdf_path = await util.sync_func_to_async(convert_ppt_to_pdf)(input_path=input_file)
                if ppt_pdf_path:
                    await async_upload_preview_file_to_minio(input_file, ppt_pdf_path)
                use_markdown_loader = False

        if use_markdown_loader:
            md_file_name, local_image_dir, doc_id = await util.sync_func_to_async(convert_file_to_md)(
                file_name=file_name,
                input_file_name=input_file,
                knowledge_id=knowledge_id,
                retain_images=bool(retain_images),
            )

            if not md_file_name:
                raise Exception(f"failed to parse {file_name}, please check backend log")

            # save images to minio
            if local_image_dir and retain_images == 1:
                await async_images_to_minio(
                    local_image_dir=local_image_dir,
                    knowledge_id=knowledge_id,
                    doc_id=doc_id,
                )
            # will bepptxSave as preview file to
            if file_extension_name in ["ppt", "pptx"]:
                ppt_pdf_path = await util.sync_func_to_async(convert_ppt_to_pdf)(input_path=input_file)
                if ppt_pdf_path:
                    await async_upload_preview_file_to_minio(input_file, ppt_pdf_path)
            elif file_extension_name == "doc":
                await async_upload_preview_file_to_minio(
                    input_file.replace(".docx", ".doc"), input_file
                )

            # Handle it the same way you didmdDoc.
            loader = filetype_load_map["md"](file_path=md_file_name, encoding="utf-8")
            documents = await loader.aload()

    elif not loaded_by_mineru and file_extension_name in ["txt", "md"]:
        loader = filetype_load_map[file_extension_name](file_path=input_file, encoding="utf-8")
        documents = await loader.aload()
    elif not loaded_by_mineru:
        if etl_for_lm_url:
            if file_extension_name in ["pdf"]:
                # Determine if the document is damaged
                if is_pdf_damaged(input_file):
                    raise Exception('The file is damaged.')
            etl4lm_settings = knowledge_conf.etl4lm
            loader = Etl4lmLoader(
                file_name,
                input_file,
                unstructured_api_url=etl4lm_settings.url,
                ocr_sdk_url=etl4lm_settings.ocr_sdk_url,
                force_ocr=bool(force_ocr),
                enable_formular=bool(enable_formula),
                timeout=etl4lm_settings.timeout,
                filter_page_header_footer=bool(filter_page_header_footer),
                knowledge_id=knowledge_id,
            )
            documents = await loader.aload()
            parse_type = ParseType.ETL4LM.value
            partitions = loader.partitions
            partitions = parse_partitions(partitions)
        else:
            if file_extension_name in ['pdf']:
                md_file_name, local_image_dir, doc_id = await util.sync_func_to_async(convert_file_to_md)(
                    file_name=file_name,
                    input_file_name=input_file,
                    knowledge_id=knowledge_id,
                    retain_images=bool(retain_images),
                )
                if not md_file_name: raise Exception(f"failed to parse {file_name}, please check backend log")

                # save images to minio
                if local_image_dir and retain_images == 1:
                    await async_images_to_minio(
                        local_image_dir=local_image_dir,
                        knowledge_id=knowledge_id,
                        doc_id=doc_id,
                    )
                    # Handle it the same way you didmdDoc.
                loader = filetype_load_map["md"](file_path=md_file_name, encoding="utf-8")
                documents = await loader.aload()
            else:
                if file_extension_name not in filetype_load_map:
                    raise Exception("Type not supported")
                loader = filetype_load_map[file_extension_name](file_path=input_file)
                documents = await loader.aload()

    if parse_only:
        parse_documents = texts if file_extension_name in ["xls", "xlsx", "csv"] and not loaded_by_mineru else documents
        raw_texts, metadatas = _documents_to_raw_parse_result(parse_documents, file_name)
        logger.info(f"file_parse_only_over file_name=={file_name}")
        if return_chunking_warning:
            return raw_texts, metadatas, parse_type, partitions, chunking_warning
        return raw_texts, metadatas, parse_type, partitions

    logger.info(f"start_extract_title file_name={file_name}")
    if llm:
        t = time.time()
        for one in documents:
            # Configured correlationllmIf so, summarize the document
            title = await async_extract_title(
                llm=llm,
                text=one.page_content,
                abstract_prompt=knowledge_llm.abstract_prompt,
            )
            # remove <think>.*</think> tag content
            one.metadata["title"] = parse_document_title(title)
        logger.info("file_extract_title=success timecost={}", time.time() - t)

    if file_extension_name in ["xls", "xlsx", "csv"] and not loaded_by_mineru:
        for one in texts:
            one.metadata["title"] = documents[0].metadata.get("title", "")
    else:
        if not loaded_by_mineru:
            documents = _clean_documents_before_chunking(documents)
        logger.info(f"start_split_text file_name={file_name}")
        texts, chunking_warning = await _async_split_documents_by_strategy(
            invoke_user_id,
            documents,
            separator,
            separator_rule,
            chunk_size,
            chunk_overlap,
            chunking_strategy,
            semantic_min_chunk_size,
            semantic_max_chunk_size,
            semantic_chunk_overlap,
            semantic_max_chars_per_request,
            similarity_threshold,
            clean_text_after_table_extraction=loaded_by_mineru,
        )

    raw_texts = [t.page_content for t in texts]
    logger.info(f"start_process_metadata file_name={file_name}")
    metadatas = [

        Metadata(
            bbox=json.dumps({"chunk_bboxes": t.metadata.get("chunk_bboxes", "")}),
            page=(
                t.metadata["chunk_bboxes"][0].get("page")
                if t.metadata.get("chunk_bboxes", None)
                else t.metadata.get("page", 0)
            ),
            document_name=file_name,
            abstract=t.metadata.get("title", ""),
            chunk_index=t_index,
            source_start=_metadata_source_offset(t.metadata.get("source_start")),
            source_end=_metadata_source_offset(t.metadata.get("source_end")),
            overlap_context=_metadata_text(t.metadata.get("overlap_context")),
            doc_title=_metadata_text(t.metadata.get("doc_title")),
            sub_document=_metadata_text(t.metadata.get("sub_document")),
            section_path=_metadata_text(t.metadata.get("section_path")),
            chunk_type=_metadata_text(t.metadata.get("chunk_type")),
            page_start=_metadata_source_offset(t.metadata.get("page_start")),
            page_end=_metadata_source_offset(t.metadata.get("page_end")),
            table_name=_metadata_text(t.metadata.get("table_name")),
            row_range=_metadata_text(t.metadata.get("row_range")),
            quality_flags=_metadata_text(t.metadata.get("quality_flags")),
            quality_score=_metadata_score(t.metadata.get("quality_score")),
            parent_start=_metadata_source_offset(t.metadata.get("parent_start")),
            parent_end=_metadata_source_offset(t.metadata.get("parent_end")),
            user_metadata={}
        )
        for t_index, t in enumerate(texts)
    ]
    logger.info(f"file_chunk_over file_name=={file_name}")
    if return_chunking_warning:
        return raw_texts, metadatas, parse_type, partitions, chunking_warning
    return raw_texts, metadatas, parse_type, partitions


async def async_read_chunk_text(
        invoke_user_id: int,
        input_file: str,
        file_name: str,
        separator: Optional[List[str]],
        separator_rule: Optional[List[str]],
        chunk_size: int,
        chunk_overlap: int,
        knowledge_id: Optional[int] = None,
        retain_images: int = 1,
        enable_formula: int = 1,
        force_ocr: int = 1,
        filter_page_header_footer: int = 0,
        excel_rule: ExcelRule = None,
        no_summary: bool = False,
        chunking_strategy: int = 2,
        semantic_min_chunk_size: int = KNOWLEDGE_MIN_CHUNK_SIZE,
        semantic_max_chunk_size: int = 1200,
        semantic_chunk_overlap: int = 80,
        semantic_max_chars_per_request: int = 100000,
        similarity_threshold: Optional[float] = None,
        return_chunking_warning: bool = False,
        mineru_request_kwargs: Optional[dict] = None,
) -> (List[str], List[Metadata], str, Any):  # type: ignore
    from bisheng.knowledge.rag.file_parse_pipeline import FileParsePipeline

    request = _build_file_parse_request(
        invoke_user_id,
        input_file,
        file_name,
        separator,
        separator_rule,
        chunk_size,
        chunk_overlap,
        knowledge_id=knowledge_id,
        retain_images=retain_images,
        enable_formula=enable_formula,
        force_ocr=force_ocr,
        filter_page_header_footer=filter_page_header_footer,
        excel_rule=excel_rule,
        no_summary=no_summary,
        chunking_strategy=chunking_strategy,
        semantic_min_chunk_size=semantic_min_chunk_size,
        semantic_max_chunk_size=semantic_max_chunk_size,
        semantic_chunk_overlap=semantic_chunk_overlap,
        semantic_max_chars_per_request=semantic_max_chars_per_request,
        similarity_threshold=similarity_threshold,
        mineru_request_kwargs=mineru_request_kwargs,
    )
    result = await FileParsePipeline(request).arun()
    if return_chunking_warning:
        return result.texts, result.metadatas, result.parse_type, result.partitions, result.chunking_warning
    return result.texts, result.metadatas, result.parse_type, result.partitions


def text_knowledge(
        db_knowledge: Knowledge, db_file: KnowledgeFile, documents: List[Document]
):
    """Usetext Importknowledge"""
    embeddings = LLMService.get_bisheng_knowledge_embedding_sync(model_id=int(db_knowledge.model),
                                                                 invoke_user_id=db_file.user_id)
    vectore_client = decide_vectorstores(
        db_knowledge.collection_name, "Milvus", embeddings
    )
    logger.info("vector_init_conn_done milvus={}", db_knowledge.collection_name)
    index_name = db_knowledge.index_name or db_knowledge.collection_name
    es_client = decide_vectorstores(index_name, "ElasticKeywordsSearch", embeddings)

    separator = "\n\n"
    chunk_size = 600
    chunk_overlap = 60

    text_splitter = CharacterTextSplitter(
        separator=separator,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        add_start_index=True,
    )

    texts = text_splitter.split_documents(documents)

    logger.info(f"chunk_split knowledge_id={db_knowledge.id} size={len(texts)}")

    # Storage mysql
    file_name = documents[0].metadata.get("source")
    db_file.file_name = file_name
    with get_sync_db_session() as session:
        session.add(db_file)
        session.commit()
        session.refresh(db_file)
    result = db_file.model_dump()
    try:
        metadata = [
            {
                "file_id": db_file.id,
                "knowledge_id": f"{db_knowledge.id}",
                "page": doc.metadata.pop("page", 1),
                "source": doc.metadata.pop("source", ""),
                "bbox": doc.metadata.pop("bbox", ""),
                "extra": json.dumps(doc.metadata, ensure_ascii=False),
                "title": "",
                "chunk_index": index,
            }
            for index, doc in enumerate(documents)
        ]
        vectore_client.add_texts(
            texts=[t.page_content for t in texts], metadatas=metadata
        )

        # Storagees
        if es_client:
            es_client.add_texts(
                texts=[t.page_content for t in texts], metadatas=metadata
            )
        db_file.status = 2
        result["status"] = 2
        with get_sync_db_session() as session:
            session.add(db_file)
            session.commit()
    except Exception as e:
        logger.error(e)
        setattr(db_file, "status", 3)
        setattr(db_file, "remark", str(e)[:500])
        with get_sync_db_session() as session:
            session.add(db_file)
            session.commit()
        result["status"] = 3
        result["remark"] = str(e)[:500]
    return result


def delete_vector(collection_name: str, partition_key: str):
    try:
        embeddings = FakeEmbedding()
        vectore_client = decide_vectorstores(collection_name, 'Milvus', embeddings)
        if isinstance(vectore_client.col, Collection):
            if partition_key:
                pass
            else:
                res = vectore_client.col.drop(timeout=1)
                logger.info('act=delete_milvus col={} res={}', collection_name, res)
    except Exception as e:
        # Handle situations where a collection does not exist or where there are other errors
        logger.warning(f'act=delete_milvus_failed col={collection_name} error={str(e)}')
        # Even an error is considered a successful deletion as the goal is to ensure that there is no dirty data


def delete_es(index_name: str):
    try:
        embeddings = FakeEmbedding()
        esvectore_client = decide_vectorstores(index_name, 'ElasticKeywordsSearch', embeddings)

        if esvectore_client:
            res = esvectore_client.client.indices.delete(index=index_name, ignore=[400, 404])
            logger.info(f'act=delete_es index={index_name} res={res}')
    except Exception as e:
        # Dealing with non-existent indexes or other errors
        logger.warning(f'act=delete_es_failed index={index_name} error={str(e)}')
        # Even an error is considered a successful deletion as the goal is to ensure that there is no dirty data


def QA_save_knowledge(db_knowledge: Knowledge, QA: QAKnowledge):
    """Usetext Importknowledge"""
    try:
        questions = QA.questions or []
        answer = json.loads(QA.answers)[0]
        extra = {}
        if QA.extra_meta:
            extra = json.loads(QA.extra_meta) or {}
        extra.update({"answer": answer, "main_question": questions[0]})
        docs = [Document(page_content=question, metadata=extra) for question in questions]
        embeddings = LLMService.get_bisheng_knowledge_embedding_sync(invoke_user_id=QA.user_id,
                                                                     model_id=int(db_knowledge.model))
        vector_client = decide_vectorstores(
            db_knowledge.collection_name, "Milvus", embeddings
        )
        es_client = decide_vectorstores(
            db_knowledge.index_name, "ElasticKeywordsSearch", embeddings
        )
        logger.info(
            f"vector_init_conn_done col={db_knowledge.collection_name} index={db_knowledge.index_name}"
        )
        # Unificationdocument
        metadata = [
            {
                "file_id": QA.id,
                "knowledge_id": f"{db_knowledge.id}",
                "page": doc.metadata.pop("page", 1),
                "source": doc.metadata.pop("source", ""),
                "bbox": doc.metadata.pop("bbox", ""),
                "title": doc.metadata.pop("title", ""),
                "chunk_index": index,
                "extra": json.dumps(doc.metadata, ensure_ascii=False),
            }
            for index, doc in enumerate(docs)
        ]
        vector_client.add_texts(
            texts=[t.page_content for t in docs], metadatas=metadata
        )
        logger.info(f"qa_save_knowledge add vector over")
        es_client.add_texts(texts=[t.page_content for t in docs], metadatas=metadata)
        logger.info(f"qa_save_knowledge add es over")

        QA.status = QAStatus.ENABLED.value
        QAKnoweldgeDao.update(QA)
    except Exception as e:
        logger.error(e)
        setattr(QA, "status", QAStatus.FAILED.value)
        setattr(QA, "remark", KnowledgeFileFailedError(exception=e).to_json_str())
        QAKnoweldgeDao.update(QA)

    return QA


def add_qa(db_knowledge: Knowledge, data: QAKnowledgeUpsert) -> QAKnowledge:
    """Usetext ImportQAknowledge"""
    if db_knowledge.type != 1:
        raise Exception("knowledge type error")
    try:
        # Similar question unified insertion
        questions = data.questions
        if questions:
            if data.id:
                qa_db = QAKnoweldgeDao.get_qa_knowledge_by_primary_id(data.id)
                qa_db.questions = questions
                qa_db.answers = data.answers
                qa = QAKnoweldgeDao.update(qa_db)
                # Needs to be deleted before insertion
                delete_vector_data(db_knowledge, [data.id])
            else:
                qa = QAKnoweldgeDao.insert_qa(data)
                telemetry_service.log_event_sync(
                    user_id=qa.user_id,
                    event_type=BaseTelemetryTypeEnum.NEW_KNOWLEDGE_FILE,
                    trace_id=trace_id_var.get()
                )

            # Right.questionTo be performedembedding, and then enter the Knowledge Base
            qa = QA_save_knowledge(db_knowledge, qa)
            return qa
    except Exception as e:
        logger.exception(e)
        raise e


def qa_status_change(qa_db: QAKnowledge, target_status: int, db_knowledge: Knowledge):
    """QA State toggle"""

    if qa_db.status == target_status:
        logger.info("qa status is same, skip")
        return
    if target_status == QAStatus.DISABLED.value:
        delete_vector_data(db_knowledge, [qa_db.id])
        qa_db.status = target_status
        QAKnoweldgeDao.update(qa_db)
    else:
        qa_db.status = QAStatus.PROCESSING.value
        QAKnoweldgeDao.update(qa_db)
        QA_save_knowledge(db_knowledge, qa_db)
    return qa_db


async def list_qa_by_knowledge_id(
        knowledge_id: int,
        page_size: int = 10,
        page_num: int = 1,
        question: Optional[str] = None,
        answer: Optional[str] = None,
        keyword: Optional[str] = None,
        status: Optional[int] = None,
) -> list[Any] | tuple[Any, Any]:
    """Get all under knowledge baseqa"""
    if not knowledge_id:
        return []

    count_sql = select(func.count(QAKnowledge.id)).where(
        QAKnowledge.knowledge_id == knowledge_id
    )
    list_sql = select(QAKnowledge).where(QAKnowledge.knowledge_id == knowledge_id)

    if status:
        count_sql = count_sql.where(QAKnowledge.status == status)
        list_sql = list_sql.where(QAKnowledge.status == status)

    if question:
        count_sql = count_sql.where(QAKnowledge.questions.like(f"%{question}%"))
        list_sql = list_sql.where(QAKnowledge.questions.like(f"%{question}%"))

    if answer:
        count_sql = count_sql.where(QAKnowledge.answers.like(f"%{answer}%"))
        list_sql = list_sql.where(QAKnowledge.answers.like(f"%{answer}%"))

    if keyword:
        count_sql = count_sql.where(
            or_(
                QAKnowledge.questions.like(f"%{keyword}%"),
                QAKnowledge.answers.like(f"%{keyword}%"),
            )
        )
        list_sql = list_sql.where(
            or_(
                QAKnowledge.answers.like(f"%{keyword}%"),
                QAKnowledge.questions.like(f"%{keyword}%"),
            )
        )

    list_sql = (
        list_sql.order_by(QAKnowledge.update_time.desc())
        .limit(page_size)
        .offset((page_num - 1) * page_size)
    )
    count = await QAKnoweldgeDao.total_count(count_sql)
    list_qa = await QAKnoweldgeDao.query_by_condition(list_sql)

    return list_qa, count


def delete_vector_data(knowledge: Knowledge, file_ids: List[int]):
    """Delete vector data, Want to make a general purpose that can be dockedlangchainright of privacyvectorDB"""
    # embeddings = FakeEmbedding()
    # vectore_config_dict: dict = settings.get_knowledge().get('vectorstores')
    # if not vectore_config_dict:
    #     raise Exception('Vector database must be configured')
    # elastic_index = knowledge.index_name or knowledge.collection_name
    # vectore_client_list = [
    #     decide_vectorstores(elastic_index, db, embeddings) if db == 'ElasticKeywordsSearch' else
    #     decide_vectorstores(knowledge.collection_name, db, embeddings)
    #     for db in vectore_config_dict.keys()
    # ]
    # logger.info('vector_init_conn_done col={} dbs={}', knowledge.collection_name,
    #             vectore_config_dict.keys())

    # for vectore_client in vectore_client_list:
    # Inquiryvector primary key
    embeddings = FakeEmbedding()
    collection_name = knowledge.collection_name
    # <g id="Bold">Medical Treatment:</g>vectordb
    vectore_client = decide_vectorstores(collection_name, "Milvus", embeddings)
    try:
        if isinstance(vectore_client.col, Collection):
            pk = vectore_client.col.query(
                expr=f"file_id in {file_ids}", output_fields=["pk"], timeout=10
            )
        else:
            pk = []
    except Exception:
        # Want to try that again?
        logger.error("timeout_except")
        vectore_client.close_connection(vectore_client.alias)
        vectore_client = decide_vectorstores(collection_name, "Milvus", embeddings)
        pk = vectore_client.col.query(
            expr=f"file_id in {file_ids}", output_fields=["pk"], timeout=10
        )
    logger.info("query_milvus pk={}", pk)
    if pk:
        res = vectore_client.col.delete(f"pk in {[p['pk'] for p in pk]}", timeout=10)
        logger.info(f"act=delete_vector file_id={file_ids} res={res}")
    vectore_client.close_connection(vectore_client.alias)

    # elastic
    index_name = knowledge.index_name or collection_name
    esvectore_client = decide_vectorstores(
        index_name, "ElasticKeywordsSearch", embeddings
    )

    if esvectore_client:
        res = esvectore_client.client.delete_by_query(
            index=index_name, body={"query": {"terms": {"metadata.file_id": file_ids}}}
        )
    logger.info(f"act=delete_es  res={res}")
    return True


def recommend_question(invoke_user_id: int, question: str, answer: str, number: int = 3) -> List[str]:
    from langchain.chains.llm import LLMChain
    from langchain_core.prompts.prompt import PromptTemplate

    prompt = """- Role: Problem Generation Specialist
        - Background: Users want to generate similar questions based on given questions and answers through artificial intelligence models in order to expand the knowledge base or for educational and testing purposes.
        - Profile: You are a professional data analyst and language modeler who specializes in extracting patterns from existing data and generating new relevant questions.
        - Constrains: Ensure that the generated questions are semantically similar to the original questions, while maintaining diversity and avoiding duplication.
        - Workflow:
        1. Analyze questions and answers entered by users and extract keywords and topics.
        2. Create similar questions based on extracted keywords and topics.
        3. Verify that the generated questions are semantically similar to the original questions and ensure diversity.
        - Examples:
        Question:"What is the capital of France?"
        Answers:"Paris"
        Buat3similar questions:
        - "What is the name of the capital of France?"
        - "Which city is the capital of France?"
        - "What country's capital is Paris?"

        Please usejson Return
        {{"questions": Generated Question List}}

        Here are the questions and answers provided by the user:
        Question:{question}
        Answers:{answer}

        You generated{number}similar questions:
    """
    llm = LLMService.get_knowledge_similar_llm(invoke_user_id)
    if not llm:
        raise KnowledgeSimilarError.http_exception()

    llm_chain = LLMChain(llm=llm, prompt=PromptTemplate.from_template(prompt))
    gen_question = llm_chain.predict(question=question, answer=answer, number=number)
    try:
        code_ret = extract_code_blocks(gen_question)
        if code_ret:
            question_dict = json.loads(code_ret[0])
            return question_dict["questions"]
        elif gen_question:
            question_dict = json.loads(gen_question)
            return question_dict.get("questions", [])
        else:
            logger.info("md_code_extract_error {}", gen_question)
        return []
    except Exception as exc:
        logger.error("recommend_question json.loads error:{}", gen_question)
        raise KnowledgeRecommendQuestionError(exception=exc, message=gen_question)


def extract_code_blocks(markdown_code_block: str):
    # Define regular expression patterns
    pattern = r"```\w*\s*(.*?)```"

    # Use re.DOTALL letting . Ability to match line breaks
    matches = re.findall(pattern, markdown_code_block, re.DOTALL)

    # Remove whitespace at both ends of each code block
    return [match.strip() for match in matches]
