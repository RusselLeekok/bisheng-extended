import asyncio
from types import SimpleNamespace

from langchain.schema.document import Document

from bisheng.knowledge.domain.models.knowledge_file import ParseType
from bisheng.knowledge.domain.schemas.knowledge_rag_schema import Metadata
from bisheng.knowledge.rag.file_parse_pipeline import (
    FileParsePipeline,
    FileParseRequest,
    KnowledgeFilePipeline,
    PreviewFilePipeline,
    TempFilePipeline,
)


def _request(no_summary=False):
    return FileParseRequest(
        invoke_user_id=1,
        input_file="demo.txt",
        file_name="demo.txt",
        separator=["\n\n", "\n"],
        separator_rule=["after", "after"],
        chunk_size=600,
        chunk_overlap=60,
        no_summary=no_summary,
    )


def test_file_parse_pipeline_preserves_legacy_result(monkeypatch):
    from bisheng.api.services import knowledge_imp

    metadata = Metadata(document_name="demo.txt", chunk_index=0)

    def fake_legacy(*args, **kwargs):
        assert kwargs["return_chunking_warning"] is True
        return ["hello"], [metadata], "un_etl4lm", {"bbox": "ok"}, "warn"

    monkeypatch.setattr(knowledge_imp, "_legacy_read_chunk_text", fake_legacy)

    result = FileParsePipeline(_request()).run()

    assert result.texts == ["hello"]
    assert result.metadatas == [metadata]
    assert result.parse_type == "un_etl4lm"
    assert result.partitions == {"bbox": "ok"}
    assert result.chunking_warning == "warn"


def test_file_parse_pipeline_preserves_async_legacy_result(monkeypatch):
    from bisheng.api.services import knowledge_imp

    metadata = Metadata(document_name="demo.txt", chunk_index=0)

    async def fake_legacy(*args, **kwargs):
        assert kwargs["return_chunking_warning"] is True
        return ["hello"], [metadata], "un_etl4lm", {}, ""

    monkeypatch.setattr(knowledge_imp, "_legacy_async_read_chunk_text", fake_legacy)

    result = asyncio.run(FileParsePipeline(_request()).arun())

    assert result.texts == ["hello"]
    assert result.metadatas == [metadata]
    assert result.parse_type == "un_etl4lm"


def test_business_pipelines_set_summary_defaults():
    preview = PreviewFilePipeline(_request(no_summary=False))
    temp = TempFilePipeline(_request(no_summary=False))
    ingest = KnowledgeFilePipeline(_request(no_summary=False))

    assert preview.request.no_summary is True
    assert temp.request.no_summary is True
    assert ingest.request.no_summary is False


def test_legacy_read_chunk_text_routes_xlsx_to_mineru(monkeypatch):
    from bisheng.api.services import knowledge_imp

    calls = {}

    class FakeMineruLoader:
        local_image_dir = ""
        doc_id = "doc-id"
        partitions = []

        def __init__(self, **kwargs):
            calls.update(kwargs)

        def load(self):
            return [Document(page_content="mineru xlsx content", metadata={})]

    monkeypatch.setattr(knowledge_imp, "MineruLoader", FakeMineruLoader)
    knowledge_conf = SimpleNamespace(
        loader_provider="mineru",
        etl4lm=SimpleNamespace(url="http://etl4lm", timeout=600, ocr_sdk_url=""),
        mineru=SimpleNamespace(url="http://mineru/file_parse", timeout=60, headers={}, request_kwargs={}),
    )
    monkeypatch.setattr(knowledge_imp, "settings", SimpleNamespace(get_knowledge=lambda: knowledge_conf))
    monkeypatch.setattr(knowledge_imp, "_clean_documents_before_chunking", lambda documents: documents)
    monkeypatch.setattr(knowledge_imp, "_split_documents_by_strategy", lambda *args, **kwargs: (args[1], ""))

    texts, _, parse_type, _, _ = knowledge_imp._legacy_read_chunk_text(
        invoke_user_id=1,
        input_file="demo.xlsx",
        file_name="demo.xlsx",
        separator=["\n"],
        separator_rule=["after"],
        chunk_size=600,
        chunk_overlap=0,
        no_summary=True,
        return_chunking_warning=True,
    )

    assert texts == ["mineru xlsx content"]
    assert parse_type == ParseType.MINERU.value
    assert calls["url"] == "http://mineru/file_parse"
    assert calls["file_path"] == "demo.xlsx"


def test_mineru_loader_support_is_limited_to_configured_extensions():
    from bisheng.api.services import knowledge_imp

    knowledge_conf = SimpleNamespace(
        loader_provider="mineru",
        mineru=SimpleNamespace(url="http://mineru/file_parse"),
    )

    assert knowledge_imp._should_use_mineru_loader("pdf", knowledge_conf) is True
    assert knowledge_imp._should_use_mineru_loader("doc", knowledge_conf) is True
    assert knowledge_imp._should_use_mineru_loader("docx", knowledge_conf) is True
    assert knowledge_imp._should_use_mineru_loader("ppt", knowledge_conf) is True
    assert knowledge_imp._should_use_mineru_loader("pptx", knowledge_conf) is True
    assert knowledge_imp._should_use_mineru_loader("xlsx", knowledge_conf) is True
    assert knowledge_imp._should_use_mineru_loader("png", knowledge_conf) is True
    assert knowledge_imp._should_use_mineru_loader("csv", knowledge_conf) is False


def test_prepare_mineru_input_converts_legacy_office_files(monkeypatch):
    from bisheng.api.services import knowledge_imp

    monkeypatch.setattr(knowledge_imp, "convert_doc_to_docx", lambda input_doc_path: "demo.docx")
    monkeypatch.setattr(knowledge_imp, "convert_ppt_to_pptx", lambda input_path: "slides.pptx")

    assert knowledge_imp._prepare_mineru_input_file("demo.doc", "demo.doc", "doc") == (
        "demo.docx",
        "demo.docx",
        True,
    )
    assert knowledge_imp._prepare_mineru_input_file("slides.ppt", "slides.ppt", "ppt") == (
        "slides.pptx",
        "slides.pptx",
        True,
    )


def test_prepare_mineru_input_allows_ppt_fallback_when_conversion_fails(monkeypatch):
    from bisheng.api.services import knowledge_imp

    monkeypatch.setattr(knowledge_imp, "convert_ppt_to_pptx", lambda input_path: None)

    assert knowledge_imp._prepare_mineru_input_file("slides.ppt", "slides.ppt", "ppt") == (
        "slides.ppt",
        "slides.ppt",
        False,
    )
