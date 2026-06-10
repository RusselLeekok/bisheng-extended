from dataclasses import dataclass
from typing import Any, List, Optional

from bisheng.api.v1.schemas import ExcelRule
from bisheng.knowledge.rag.pipeline.base import BasePipeline, NormalPipeline
from bisheng.knowledge.rag.pipeline.types import PipelineConfig, PipelineResult, PipelineStage


@dataclass
class FileParseRequest:
    invoke_user_id: int
    input_file: str
    file_name: str
    separator: Optional[List[str]]
    separator_rule: Optional[List[str]]
    chunk_size: int
    chunk_overlap: int
    knowledge_id: Optional[int] = None
    retain_images: int = 1
    enable_formula: int = 1
    force_ocr: int = 1
    filter_page_header_footer: int = 0
    excel_rule: ExcelRule = None
    no_summary: bool = False
    chunking_strategy: int = 2
    semantic_min_chunk_size: int = 300
    semantic_max_chunk_size: int = 1200
    semantic_chunk_overlap: int = 80
    semantic_max_chars_per_request: int = 100000
    similarity_threshold: Optional[float] = None
    parse_only: bool = False
    mineru_request_kwargs: Optional[dict] = None


class LegacyFileParseLoader:
    """Adapter around the current parser while callers migrate to pipeline objects."""

    def __init__(self, request: FileParseRequest):
        self.request = request

    def load(self) -> PipelineResult:
        from bisheng.api.services import knowledge_imp

        texts, metadatas, parse_type, partitions, chunking_warning = knowledge_imp._legacy_read_chunk_text(
            self.request.invoke_user_id,
            self.request.input_file,
            self.request.file_name,
            self.request.separator,
            self.request.separator_rule,
            self.request.chunk_size,
            self.request.chunk_overlap,
            knowledge_id=self.request.knowledge_id,
            retain_images=self.request.retain_images,
            enable_formula=self.request.enable_formula,
            force_ocr=self.request.force_ocr,
            filter_page_header_footer=self.request.filter_page_header_footer,
            excel_rule=self.request.excel_rule,
            no_summary=self.request.no_summary,
            chunking_strategy=self.request.chunking_strategy,
            semantic_min_chunk_size=self.request.semantic_min_chunk_size,
            semantic_max_chunk_size=self.request.semantic_max_chunk_size,
            semantic_chunk_overlap=self.request.semantic_chunk_overlap,
            semantic_max_chars_per_request=self.request.semantic_max_chars_per_request,
            similarity_threshold=self.request.similarity_threshold,
            parse_only=self.request.parse_only,
            mineru_request_kwargs=self.request.mineru_request_kwargs,
            return_chunking_warning=True,
        )
        return PipelineResult(
            stage_reached=PipelineStage.LOAD,
            texts=texts,
            metadatas=metadatas,
            parse_type=parse_type,
            partitions=partitions,
            chunking_warning=chunking_warning,
        )

    async def aload(self) -> PipelineResult:
        from bisheng.api.services import knowledge_imp

        texts, metadatas, parse_type, partitions, chunking_warning = await knowledge_imp._legacy_async_read_chunk_text(
            self.request.invoke_user_id,
            self.request.input_file,
            self.request.file_name,
            self.request.separator,
            self.request.separator_rule,
            self.request.chunk_size,
            self.request.chunk_overlap,
            knowledge_id=self.request.knowledge_id,
            retain_images=self.request.retain_images,
            enable_formula=self.request.enable_formula,
            force_ocr=self.request.force_ocr,
            filter_page_header_footer=self.request.filter_page_header_footer,
            excel_rule=self.request.excel_rule,
            no_summary=self.request.no_summary,
            chunking_strategy=self.request.chunking_strategy,
            semantic_min_chunk_size=self.request.semantic_min_chunk_size,
            semantic_max_chunk_size=self.request.semantic_max_chunk_size,
            semantic_chunk_overlap=self.request.semantic_chunk_overlap,
            semantic_max_chars_per_request=self.request.semantic_max_chars_per_request,
            similarity_threshold=self.request.similarity_threshold,
            parse_only=self.request.parse_only,
            mineru_request_kwargs=self.request.mineru_request_kwargs,
            return_chunking_warning=True,
        )
        return PipelineResult(
            stage_reached=PipelineStage.LOAD,
            texts=texts,
            metadatas=metadatas,
            parse_type=parse_type,
            partitions=partitions,
            chunking_warning=chunking_warning,
        )


class FileParsePipeline(BasePipeline):
    def __init__(self, request: FileParseRequest, transformers: List = None, ingesters: List = None):
        self.request = request
        self.pipeline = NormalPipeline(
            loader=LegacyFileParseLoader(request),
            transformers=transformers,
            ingesters=ingesters,
        )

    def run(self, config: PipelineConfig = None) -> PipelineResult:
        return self.pipeline.run(config)

    async def arun(self, config: PipelineConfig = None) -> PipelineResult:
        return await self.pipeline.arun(config)


class TempFilePipeline(FileParsePipeline):
    def __init__(self, request: FileParseRequest, transformers: List = None):
        request.no_summary = True
        request.knowledge_id = request.knowledge_id or 0
        request.mineru_request_kwargs = dict(request.mineru_request_kwargs or {})
        request.mineru_request_kwargs.setdefault("return_format", "parsed")
        super().__init__(request=request, transformers=transformers)


class KnowledgeFilePipeline(FileParsePipeline):
    def __init__(self, request: FileParseRequest, transformers: List = None, ingesters: List = None):
        request.mineru_request_kwargs = dict(request.mineru_request_kwargs or {})
        request.mineru_request_kwargs["return_format"] = None
        super().__init__(request=request, transformers=transformers, ingesters=ingesters)
