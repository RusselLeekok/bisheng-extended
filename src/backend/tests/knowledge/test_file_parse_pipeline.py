import asyncio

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
