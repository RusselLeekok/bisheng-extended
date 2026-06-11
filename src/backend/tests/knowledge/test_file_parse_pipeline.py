import asyncio
import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

from langchain.schema.document import Document

from bisheng.knowledge.domain.models.knowledge_file import ParseType
from bisheng.knowledge.domain.schemas.knowledge_rag_schema import Metadata
from bisheng.knowledge.rag.file_parse_pipeline import (
    FileParsePipeline,
    FileParseRequest,
    KnowledgeFilePipeline,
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
    temp = TempFilePipeline(_request(no_summary=False))
    ingest = KnowledgeFilePipeline(_request(no_summary=False))

    assert temp.request.no_summary is True
    assert temp.request.parse_only is False
    assert ingest.request.no_summary is False
    assert ingest.request.parse_only is False


def test_temp_file_pipeline_preserves_parse_only_request(monkeypatch):
    from bisheng.api.services import knowledge_imp

    metadata = Metadata(document_name="demo.txt", chunk_index=0)
    request = _request()
    request.parse_only = True

    def fake_legacy(*args, **kwargs):
        assert kwargs["parse_only"] is True
        assert kwargs["return_chunking_warning"] is True
        return ["raw text"], [metadata], "un_etl4lm", {}, ""

    monkeypatch.setattr(knowledge_imp, "_legacy_read_chunk_text", fake_legacy)

    result = TempFilePipeline(request).run()

    assert result.texts == ["raw text"]


def test_temp_file_pipeline_defaults_mineru_return_format_to_parsed():
    request = _request()

    temp = TempFilePipeline(request)

    assert temp.request.mineru_request_kwargs == {"return_format": "parsed"}


def test_temp_file_pipeline_preserves_explicit_mineru_return_format():
    request = _request()
    request.mineru_request_kwargs = {"return_format": "content_list", "parse_method": "ocr"}

    temp = TempFilePipeline(request)

    assert temp.request.mineru_request_kwargs == {
        "return_format": "content_list",
        "parse_method": "ocr",
    }


def test_knowledge_file_pipeline_forces_mineru_content_list_text_parse():
    request = _request()
    request.mineru_request_kwargs = {"return_format": "parsed", "parse_method": "ocr"}

    ingest = KnowledgeFilePipeline(request)

    assert ingest.request.mineru_request_kwargs == {
        "return_format": None,
        "parse_method": "ocr",
    }


def test_mineru_request_kwargs_override_can_remove_global_return_format():
    from bisheng.api.services import knowledge_imp

    merged = knowledge_imp._merge_mineru_request_kwargs(
        {"return_format": "parsed", "parse_method": "auto", "backend": "pipeline"},
        {"return_format": None},
    )

    assert merged == {
        "parse_method": "auto",
        "backend": "pipeline",
    }


def test_knowledge_file_pipeline_keeps_chunking_enabled(monkeypatch):
    from bisheng.api.services import knowledge_imp

    metadata = Metadata(document_name="demo.txt", chunk_index=0)

    def fake_legacy(*args, **kwargs):
        assert kwargs["parse_only"] is False
        assert kwargs["return_chunking_warning"] is True
        return ["chunk text"], [metadata], "un_etl4lm", {}, ""

    monkeypatch.setattr(knowledge_imp, "_legacy_read_chunk_text", fake_legacy)

    result = KnowledgeFilePipeline(_request()).run()

    assert result.texts == ["chunk text"]


def test_legacy_read_chunk_text_parse_only_skips_chunking(monkeypatch):
    from bisheng.api.services import knowledge_imp

    class FakeTextLoader:
        def __init__(self, file_path, encoding=None):
            self.file_path = file_path
            self.encoding = encoding

        def load(self):
            return [Document(page_content="raw parsed text", metadata={"page": 0})]

    monkeypatch.setattr(knowledge_imp, "settings", SimpleNamespace(get_knowledge=lambda: SimpleNamespace(
        loader_provider="etl4lm",
        etl4lm=SimpleNamespace(url="", timeout=600, ocr_sdk_url=""),
        mineru=SimpleNamespace(url="", timeout=60, headers={}, request_kwargs={}),
    )))
    monkeypatch.setitem(knowledge_imp.filetype_load_map, "txt", FakeTextLoader)
    monkeypatch.setattr(
        knowledge_imp,
        "_split_documents_by_strategy",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("chunking should be skipped")),
    )

    texts, metadatas, parse_type, _, _ = knowledge_imp._legacy_read_chunk_text(
        invoke_user_id=1,
        input_file="demo.txt",
        file_name="demo.txt",
        separator=["\n"],
        separator_rule=["after"],
        chunk_size=600,
        chunk_overlap=0,
        no_summary=True,
        parse_only=True,
        return_chunking_warning=True,
    )

    assert texts == ["raw parsed text"]
    assert metadatas[0].document_name == "demo.txt"
    assert metadatas[0].chunk_index == 0
    assert parse_type == "un_etl4lm"


def test_legacy_read_chunk_text_parse_only_filters_empty_documents(monkeypatch):
    from bisheng.api.services import knowledge_imp

    class FakeTextLoader:
        def __init__(self, file_path, encoding=None):
            self.file_path = file_path
            self.encoding = encoding

        def load(self):
            return [
                Document(page_content="   ", metadata={"page": 0}),
                Document(page_content="useful text", metadata={"page": 1}),
            ]

    monkeypatch.setattr(knowledge_imp, "settings", SimpleNamespace(get_knowledge=lambda: SimpleNamespace(
        loader_provider="etl4lm",
        etl4lm=SimpleNamespace(url="", timeout=600, ocr_sdk_url=""),
        mineru=SimpleNamespace(url="", timeout=60, headers={}, request_kwargs={}),
    )))
    monkeypatch.setitem(knowledge_imp.filetype_load_map, "txt", FakeTextLoader)

    texts, metadatas, _, _, _ = knowledge_imp._legacy_read_chunk_text(
        invoke_user_id=1,
        input_file="demo.txt",
        file_name="demo.txt",
        separator=["\n"],
        separator_rule=["after"],
        chunk_size=600,
        chunk_overlap=0,
        no_summary=True,
        parse_only=True,
        return_chunking_warning=True,
    )

    assert texts == ["useful text"]
    assert metadatas[0].page == 1
    assert metadatas[0].chunk_index == 0


def test_legacy_read_chunk_text_routes_xlsx_to_local_parser(monkeypatch, tmp_path):
    from bisheng.api.services import knowledge_imp

    md_dir = tmp_path / "md"
    md_dir.mkdir()
    (md_dir / "sheet.md").write_text("local excel content", encoding="utf-8")

    class FakeMineruLoader:
        def __init__(self, **kwargs):
            raise AssertionError("xlsx should use local parser by default")

    monkeypatch.setattr(knowledge_imp, "MineruLoader", FakeMineruLoader)
    knowledge_conf = SimpleNamespace(
        loader_provider="mineru",
        etl4lm=SimpleNamespace(url="http://etl4lm", timeout=600, ocr_sdk_url=""),
        mineru=SimpleNamespace(url="http://mineru/file_parse", timeout=60, headers={}, request_kwargs={}),
    )
    monkeypatch.setattr(knowledge_imp, "settings", SimpleNamespace(get_knowledge=lambda: knowledge_conf))
    monkeypatch.setattr(knowledge_imp, "convert_file_to_md", lambda **kwargs: (str(md_dir), None, "doc-id"))

    texts, metadatas, parse_type, _, _ = knowledge_imp._legacy_read_chunk_text(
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

    assert texts == ["local excel content"]
    assert metadatas[0].chunk_index == 0
    assert parse_type == ParseType.UN_ETL4LM.value


def test_legacy_read_chunk_text_mineru_request_kwargs_override_global(monkeypatch):
    from bisheng.api.services import knowledge_imp

    calls = {}

    class FakeMineruLoader:
        local_image_dir = ""
        doc_id = "doc-id"
        partitions = []

        def __init__(self, **kwargs):
            calls.update(kwargs)

        def load(self):
            return [Document(page_content="mineru pdf content", metadata={})]

    knowledge_conf = SimpleNamespace(
        loader_provider="mineru",
        etl4lm=SimpleNamespace(url="http://etl4lm", timeout=600, ocr_sdk_url=""),
        mineru=SimpleNamespace(
            url="http://mineru/file_parse",
            timeout=60,
            headers={},
            request_kwargs={"parse_method": "auto", "return_content_list": True, "backend": "pipeline"},
        ),
    )
    monkeypatch.setattr(knowledge_imp, "MineruLoader", FakeMineruLoader)
    monkeypatch.setattr(knowledge_imp, "settings", SimpleNamespace(get_knowledge=lambda: knowledge_conf))

    texts, _, parse_type, _, _ = knowledge_imp._legacy_read_chunk_text(
        invoke_user_id=1,
        input_file="demo.docx",
        file_name="demo.docx",
        separator=["\n"],
        separator_rule=["after"],
        chunk_size=600,
        chunk_overlap=0,
        no_summary=True,
        parse_only=True,
        mineru_request_kwargs={"parse_method": "ocr", "return_content_list": False},
        return_chunking_warning=True,
    )

    assert texts == ["mineru pdf content"]
    assert parse_type == ParseType.MINERU.value
    assert calls["request_kwargs"] == {
        "parse_method": "ocr",
        "return_content_list": False,
        "backend": "pipeline",
    }


def test_legacy_read_chunk_text_falls_back_local_when_mineru_empty(monkeypatch, tmp_path):
    from bisheng.api.services import knowledge_imp
    from bisheng.common.errcode.knowledge import KnowledgeFileEmptyError

    class EmptyMineruLoader:
        local_image_dir = ""
        doc_id = "doc-id"
        partitions = []

        def __init__(self, **kwargs):
            pass

        def load(self):
            raise KnowledgeFileEmptyError()

    md_dir = tmp_path / "md"
    md_dir.mkdir()
    (md_dir / "sheet.md").write_text("local excel content", encoding="utf-8")

    knowledge_conf = SimpleNamespace(
        loader_provider="mineru",
        etl4lm=SimpleNamespace(url="http://etl4lm", timeout=600, ocr_sdk_url=""),
        mineru=SimpleNamespace(url="http://mineru/file_parse", timeout=60, headers={}, request_kwargs={}),
    )
    monkeypatch.setattr(knowledge_imp, "MineruLoader", EmptyMineruLoader)
    monkeypatch.setattr(knowledge_imp, "settings", SimpleNamespace(get_knowledge=lambda: knowledge_conf))
    monkeypatch.setattr(knowledge_imp, "convert_file_to_md", lambda **kwargs: (str(md_dir), None, "doc-id"))

    texts, metadatas, parse_type, _, _ = knowledge_imp._legacy_read_chunk_text(
        invoke_user_id=1,
        input_file="demo.xlsx",
        file_name="demo.xlsx",
        separator=["\n"],
        separator_rule=["after"],
        chunk_size=600,
        chunk_overlap=0,
        no_summary=True,
        parse_only=True,
        return_chunking_warning=True,
    )

    assert texts == ["local excel content"]
    assert metadatas[0].chunk_index == 0
    assert parse_type == ParseType.UN_ETL4LM.value


def test_legacy_async_read_chunk_text_falls_back_local_when_mineru_empty(monkeypatch, tmp_path):
    from bisheng.api.services import knowledge_imp
    from bisheng.common.errcode.knowledge import KnowledgeFileEmptyError

    class EmptyMineruLoader:
        local_image_dir = ""
        doc_id = "doc-id"
        partitions = []

        def __init__(self, **kwargs):
            pass

        async def aload(self):
            raise KnowledgeFileEmptyError()

    md_dir = tmp_path / "md"
    md_dir.mkdir()
    (md_dir / "sheet.md").write_text("local async excel content", encoding="utf-8")

    knowledge_conf = SimpleNamespace(
        loader_provider="mineru",
        etl4lm=SimpleNamespace(url="http://etl4lm", timeout=600, ocr_sdk_url=""),
        mineru=SimpleNamespace(url="http://mineru/file_parse", timeout=60, headers={}, request_kwargs={}),
    )

    async def fake_async_get_knowledge():
        return knowledge_conf

    monkeypatch.setattr(knowledge_imp, "MineruLoader", EmptyMineruLoader)
    monkeypatch.setattr(knowledge_imp, "settings", SimpleNamespace(async_get_knowledge=fake_async_get_knowledge))
    monkeypatch.setattr(knowledge_imp, "convert_file_to_md", lambda **kwargs: (str(md_dir), None, "doc-id"))

    texts, metadatas, parse_type, _, _ = asyncio.run(knowledge_imp._legacy_async_read_chunk_text(
        invoke_user_id=1,
        input_file="demo.xlsx",
        file_name="demo.xlsx",
        separator=["\n"],
        separator_rule=["after"],
        chunk_size=600,
        chunk_overlap=0,
        no_summary=True,
        parse_only=True,
        return_chunking_warning=True,
    ))

    assert texts == ["local async excel content"]
    assert metadatas[0].chunk_index == 0
    assert parse_type == ParseType.UN_ETL4LM.value


def test_replace_mineru_image_paths_in_markdown_documents(monkeypatch, tmp_path):
    from bisheng.api.services import knowledge_imp

    image_dir = tmp_path / "images"
    image_dir.mkdir()
    (image_dir / "fig.png").write_bytes(b"image")
    monkeypatch.setattr(
        knowledge_imp,
        "get_minio_storage_sync",
        lambda: SimpleNamespace(bucket="bisheng"),
    )
    documents = [Document(page_content="![image](images/fig.png)", metadata={})]

    knowledge_imp._replace_mineru_image_paths_in_documents(
        documents=documents,
        local_image_dir=str(image_dir),
        knowledge_id=None,
        doc_id="doc-id",
    )

    assert documents[0].page_content == "![image](/bisheng/tmp/images/doc-id/fig.png)"


def test_replace_mineru_image_paths_in_raw_content_list(monkeypatch, tmp_path):
    from bisheng.api.services import knowledge_imp

    image_dir = tmp_path / "images"
    image_dir.mkdir()
    (image_dir / "fig.png").write_bytes(b"image")
    monkeypatch.setattr(
        knowledge_imp,
        "get_minio_storage_sync",
        lambda: SimpleNamespace(bucket="bisheng"),
    )
    content = json.dumps([{"type": "image", "img_path": "images/fig.png"}], ensure_ascii=False)
    documents = [Document(page_content=content, metadata={})]

    knowledge_imp._replace_mineru_image_paths_in_documents(
        documents=documents,
        local_image_dir=str(image_dir),
        knowledge_id=10,
        doc_id="doc-id",
    )

    parsed = json.loads(documents[0].page_content)
    assert parsed[0]["img_path"] == "/bisheng/knowledge/images/10/doc-id/fig.png"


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
    assert knowledge_imp._should_use_mineru_loader("xls", knowledge_conf) is False
    assert knowledge_imp._should_use_mineru_loader("xlsx", knowledge_conf) is False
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


def test_mineru_loader_uses_content_list_defaults(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": json.dumps([
                            {"type": "text", "text": "hello", "bbox": [0, 0, 1, 1], "page_idx": 0}
                        ]),
                        "middle_json": "",
                        "images": {},
                    }
                }
            }

    def fake_post(url, files, data, timeout, headers):
        captured.update({
            "url": url,
            "data": data,
            "timeout": timeout,
            "headers": headers,
        })
        return FakeResponse()

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")
    monkeypatch.setattr(mineru_loader.requests, "post", fake_post)

    docs = mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
        timeout=123,
        headers={"X-Test": "1"},
    ).load()

    assert docs[0].page_content == "hello\n"
    assert captured["data"]["parse_method"] == "auto"
    assert captured["data"]["return_content_list"] is True
    assert "return_md" not in captured["data"]
    assert "return_middle_json" not in captured["data"]


def test_mineru_loader_prefers_content_list_when_pdf_info_is_empty(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.docx": {
                        "content_list": json.dumps([
                            {"type": "text", "text": "fallback text", "bbox": [0, 0, 1, 1], "page_idx": 0}
                        ]),
                        "middle_json": json.dumps({"pdf_info": [{"page_idx": 0, "preproc_blocks": []}]}),
                        "images": {},
                    }
                }
            }

    file_path = tmp_path / "demo.docx"
    file_path.write_bytes(b"docx")
    monkeypatch.setattr(mineru_loader.requests, "post", lambda *args, **kwargs: FakeResponse())

    docs = mineru_loader.MineruLoader(
        file_name="demo.docx",
        file_path=str(file_path),
        url="http://mineru/file_parse",
    ).load()

    assert docs[0].page_content == "fallback text\n"


def test_mineru_loader_returns_raw_content_list_when_explicitly_requested(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": json.dumps([
                            {"type": "text", "text": "hello", "page_idx": 0}
                        ]),
                        "middle_json": "",
                        "images": {},
                    }
                }
            }

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")
    monkeypatch.setattr(mineru_loader.requests, "post", lambda *args, **kwargs: FakeResponse())

    docs = mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
        request_kwargs={"return_format": "content_list"},
    ).load()

    assert json.loads(docs[0].page_content) == [{"type": "text", "text": "hello", "page_idx": 0}]


def test_mineru_loader_returns_raw_middle_json(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": "",
                        "middle_json": json.dumps({"pdf_info": [{"page_idx": 0}]}),
                        "images": {},
                    }
                }
            }

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")
    monkeypatch.setattr(mineru_loader.requests, "post", lambda *args, **kwargs: FakeResponse())

    docs = mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
        request_kwargs={"return_format": "middle"},
    ).load()

    assert json.loads(docs[0].page_content) == {"pdf_info": [{"page_idx": 0}]}


def test_mineru_loader_merges_content_list_table_body(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": json.dumps([
                            {
                                "type": "table",
                                "table_body": [["指标", "数值"], ["A", "10"]],
                                "bbox": [0, 0, 10, 10],
                                "page_idx": 0,
                            }
                        ]),
                        "middle_json": "",
                        "images": {},
                    }
                }
            }

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")
    monkeypatch.setattr(mineru_loader.requests, "post", lambda *args, **kwargs: FakeResponse())

    docs = mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
    ).load()

    assert "| 指标 | 数值 |" in docs[0].page_content
    assert "| A | 10 |" in docs[0].page_content
    assert docs[0].metadata["types"] == ["table"]


def test_mineru_loader_keeps_content_list_table_caption_and_notes(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": json.dumps([
                            {
                                "type": "table",
                                "table_title": "表1 科研工作量",
                                "table_body": [["项目", "分值"], ["论文", "10"]],
                                "annotation": [
                                    {
                                        "lines": [
                                            {
                                                "spans": [
                                                    {"content": "注：按实际到账经费计算"}
                                                ]
                                            }
                                        ]
                                    }
                                ],
                                "table_note": ["说明：同一成果不重复计算"],
                                "bbox": [0, 0, 10, 10],
                                "page_idx": 0,
                            }
                        ]),
                        "middle_json": "",
                        "images": {},
                    }
                }
            }

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")
    monkeypatch.setattr(mineru_loader.requests, "post", lambda *args, **kwargs: FakeResponse())

    docs = mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
    ).load()

    content = docs[0].page_content
    assert content.index("表1 科研工作量") < content.index("| 项目 | 分值 |")
    assert content.index("| 论文 | 10 |") < content.index("说明：同一成果不重复计算")
    assert "注：按实际到账经费计算" in content
    assert docs[0].metadata["types"] == ["table"]


def test_mineru_loader_merges_content_list_html_table(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": json.dumps([
                            {
                                "type": "table",
                                "html": (
                                    "<table><tr><td>指标</td><td>数值</td></tr>"
                                    "<tr><td>B</td><td>20</td></tr></table>"
                                ),
                                "bbox": [0, 0, 10, 10],
                                "page_idx": 0,
                            }
                        ]),
                        "middle_json": "",
                        "images": {},
                    }
                }
            }

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")
    monkeypatch.setattr(mineru_loader.requests, "post", lambda *args, **kwargs: FakeResponse())

    docs = mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
    ).load()

    assert "| 指标 | 数值 |" in docs[0].page_content
    assert "| B | 20 |" in docs[0].page_content
    assert docs[0].metadata["types"] == ["table"]


def test_mineru_loader_converts_html_tables_in_parsed_content(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": "",
                        "middle_json": "",
                        "md_content": (
                            "# title\n\n"
                            "<table><tr><td><p><strong>A</strong></p></td>"
                            "<td><p>B</p></td></tr><tr><td><p>1</p></td>"
                            "<td><p>2</p></td></tr></table>"
                        ),
                        "images": {},
                    }
                }
            }

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")

    def fake_post(url, files, data, timeout, headers):
        captured.update(data)
        return FakeResponse()

    monkeypatch.setattr(mineru_loader.requests, "post", fake_post)

    docs = mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
        request_kwargs={"return_format": "parsed"},
    ).load()

    assert captured["return_md"] is True
    assert "<table" not in docs[0].page_content
    assert "| A | B |" in docs[0].page_content
    assert "| 1 | 2 |" in docs[0].page_content


def test_mineru_loader_does_not_duplicate_image_suffix(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": "",
                        "middle_json": "",
                        "md_content": "![image](images/fig.png)",
                        "images": {
                            "fig.png": "data:image/png;base64,aW1hZ2U=",
                        },
                    }
                }
            }

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")
    monkeypatch.setattr(mineru_loader.requests, "post", lambda *args, **kwargs: FakeResponse())

    docs = mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
        request_kwargs={"return_format": "parsed"},
    ).load()

    assert "images/fig.png" in docs[0].page_content
    assert "fig.png.png" not in docs[0].page_content


def test_mineru_loader_preserves_parse_method_when_returning_parsed(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": "",
                        "middle_json": "",
                        "md_content": "plain text",
                        "images": {},
                    }
                }
            }

    def fake_post(url, files, data, timeout, headers):
        captured.update(data)
        return FakeResponse()

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")
    monkeypatch.setattr(mineru_loader.requests, "post", fake_post)

    docs = mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
        request_kwargs={"parse_method": "txt", "return_format": "parsed"},
    ).load()

    assert docs[0].page_content == "plain text"
    assert captured["parse_method"] == "txt"
    assert captured["is_ocr"] is False
    assert captured["return_md"] is True


def test_mineru_loader_enables_ocr_for_ocr_parse_method(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": json.dumps([
                            {"type": "text", "text": "ocr text", "page_idx": 0}
                        ]),
                        "middle_json": "",
                        "images": {},
                    }
                }
            }

    def fake_post(url, files, data, timeout, headers):
        captured.update(data)
        return FakeResponse()

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")
    monkeypatch.setattr(mineru_loader.requests, "post", fake_post)

    mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
        request_kwargs={"parse_method": "ocr"},
    ).load()

    assert captured["parse_method"] == "ocr"
    assert captured["is_ocr"] is True


def test_mineru_loader_falls_back_to_pdf_info_when_content_list_is_empty(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": json.dumps([{"type": "text", "text": "", "page_idx": 0}]),
                        "middle_json": json.dumps({
                            "pdf_info": [
                                {
                                    "page_idx": 0,
                                    "preproc_blocks": [
                                        {
                                            "type": "text",
                                            "bbox": [0, 0, 1, 1],
                                            "lines": [
                                                {"spans": [{"content": "pdf info text"}]}
                                            ],
                                        }
                                    ],
                                }
                            ]
                        }),
                        "images": {},
                    }
                }
            }

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")
    monkeypatch.setattr(mineru_loader.requests, "post", lambda *args, **kwargs: FakeResponse())

    docs = mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
        request_kwargs={"return_middle_json": True},
    ).load()

    assert docs[0].page_content == "pdf info text\n"


def test_mineru_loader_merges_structured_pdf_info_table_fields(monkeypatch, tmp_path):
    from bisheng.api.services import mineru_loader

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.pdf": {
                        "content_list": "",
                        "middle_json": json.dumps({
                            "pdf_info": [
                                {
                                    "page_idx": 0,
                                    "preproc_blocks": [
                                        {
                                            "type": "table",
                                            "bbox": [0, 0, 10, 10],
                                            "table_caption": ["caption"],
                                            "para_blocks": [
                                                {
                                                    "type": "table",
                                                    "table_body": [
                                                        ["name", "value"],
                                                        ["foo", "bar"],
                                                    ],
                                                }
                                            ],
                                            "table_footnote": ["footnote"],
                                            "annotation": [
                                                {
                                                    "lines": [
                                                        {
                                                            "spans": [
                                                                {"content": "annotation"}
                                                            ]
                                                        }
                                                    ]
                                                }
                                            ],
                                        }
                                    ],
                                }
                            ]
                        }),
                        "images": {},
                    }
                }
            }

    file_path = tmp_path / "demo.pdf"
    file_path.write_bytes(b"pdf")
    monkeypatch.setattr(mineru_loader.requests, "post", lambda *args, **kwargs: FakeResponse())

    docs = mineru_loader.MineruLoader(
        file_name="demo.pdf",
        file_path=str(file_path),
        url="http://mineru/file_parse",
        request_kwargs={"return_format": "middle_json.pdf_info"},
    ).load()

    assert "caption" in docs[0].page_content
    assert "| name | value |" in docs[0].page_content
    assert "| foo | bar |" in docs[0].page_content
    assert "footnote" in docs[0].page_content
    assert "annotation" in docs[0].page_content
    assert docs[0].metadata["types"] == ["table"]


def test_mineru_loader_raises_when_merged_content_is_empty(monkeypatch, tmp_path):
    import pytest

    from bisheng.api.services import mineru_loader
    from bisheng.common.errcode.knowledge import KnowledgeFileEmptyError

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": {
                    "demo.docx": {
                        "content_list": json.dumps([{"type": "text", "text": "", "page_idx": 0}]),
                        "middle_json": json.dumps({"pdf_info": [{"page_idx": 0, "preproc_blocks": []}]}),
                        "images": {},
                    }
                }
            }

    file_path = tmp_path / "demo.docx"
    file_path.write_bytes(b"docx")
    monkeypatch.setattr(mineru_loader.requests, "post", lambda *args, **kwargs: FakeResponse())

    with pytest.raises(KnowledgeFileEmptyError):
        mineru_loader.MineruLoader(
            file_name="demo.docx",
            file_path=str(file_path),
            url="http://mineru/file_parse",
        ).load()


def test_mineru_table_extraction_happens_before_text_cleaning(monkeypatch):
    from bisheng.api.services import knowledge_imp

    captured = {}

    class FakeEmbeddingChunkingStrategy:
        def __init__(self, **kwargs):
            pass

        def split_documents(self, documents):
            captured["documents"] = documents
            return documents

    monkeypatch.setattr(knowledge_imp, "_get_chunking_embedding_model", lambda invoke_user_id: object())
    monkeypatch.setattr(knowledge_imp, "EmbeddingChunkingStrategy", FakeEmbeddingChunkingStrategy)

    doc = Document(
        page_content=(
            "第一段\u200b文本\n\n"
            "| 指标 | 数值 |\n"
            "| --- | --- |\n"
            "| A\u200b项 | 10 |\n\n"
            "第二段\u200b文本"
        ),
        metadata={},
    )

    chunks, warning = knowledge_imp._split_documents_by_strategy(
        invoke_user_id=1,
        documents=[doc],
        separator=["\n\n", "\n"],
        separator_rule=["after", "after"],
        chunk_size=600,
        chunk_overlap=0,
        chunking_strategy=2,
        semantic_min_chunk_size=300,
        semantic_max_chunk_size=1200,
        semantic_chunk_overlap=80,
        semantic_max_chars_per_request=100000,
        clean_text_after_table_extraction=True,
    )

    semantic_input = "\n".join(one.page_content for one in captured["documents"])
    assert warning == ""
    assert "| 指标 | 数值 |" not in semantic_input
    assert "第一段文本" in semantic_input
    assert "第二段文本" in semantic_input
    assert "\u200b" not in semantic_input
    assert any("| 指标 | 数值 |" in chunk.page_content for chunk in chunks)


def test_table_chunks_are_not_merged_with_text_chunks():
    from bisheng.api.services import knowledge_imp

    documents = [
        Document(page_content="短文本", metadata={"source_start": 0, "source_end": 3}),
        Document(
            page_content="| 指标 | 数值 |\n| --- | --- |\n| A | 10 |",
            metadata={"chunk_type": "Table", "source_start": 3, "source_end": 40},
        ),
        Document(page_content="后续文本", metadata={"source_start": 40, "source_end": 44}),
    ]

    merged = knowledge_imp._merge_small_documents(documents)

    assert len(merged) == 3
    assert merged[1].metadata["chunk_type"] == "Table"
    assert merged[1].page_content.startswith("| 指标 | 数值 |")


def test_markdown_table_caption_and_note_are_removed_from_text_docs():
    from bisheng.api.services import knowledge_imp

    doc = Document(
        page_content=(
            "前置正文\n\n"
            "表1.科研项目分计算\n\n"
            "| 项目 | 分值 |\n"
            "| --- | --- |\n"
            "| 论文 | 10 |\n\n"
            "注：\n\n"
            "①同一成果不重复计算。\n\n"
            "后续正文"
        ),
        metadata={},
    )

    text_docs, table_docs = knowledge_imp._split_table_aware_documents([doc])

    text_content = "\n".join(one.page_content for one in text_docs)
    assert "表1.科研项目分计算" not in text_content
    assert "注：" not in text_content
    assert "①同一成果不重复计算。" not in text_content
    assert "后续正文" in text_content
    assert len(table_docs) == 1
    assert table_docs[0].metadata["table_name"] == "表1.科研项目分计算"
    assert "注：" in table_docs[0].page_content
    assert "①同一成果不重复计算。" in table_docs[0].page_content


def test_inline_table_note_does_not_consume_following_numbered_body():
    from bisheng.api.services import knowledge_imp

    doc = Document(
        page_content=(
            "①参与的国家级项目：\n\n"
            "表2.参与项目\n\n"
            "| 项目 | 级别 |\n"
            "| --- | --- |\n"
            "| A | 重点 |\n\n"
            "注：N为参与申报的申报单位数量。\n\n"
            "②参与的其他纵向项目：参照横向认定科研工作量。\n\n"
            "表3.项目经费赋分\n\n"
            "| 项目 | 分值 |\n"
            "| --- | --- |\n"
            "| B | 20 |"
        ),
        metadata={},
    )

    text_docs, table_docs = knowledge_imp._split_table_aware_documents([doc])

    text_content = "\n".join(one.page_content for one in text_docs)
    assert "表2.参与项目" not in text_content
    assert "注：N为参与申报的申报单位数量。" not in text_content
    assert "②参与的其他纵向项目" in text_content
    assert len(table_docs) == 2
    assert "注：N为参与申报的申报单位数量。" in table_docs[0].page_content
    assert "②参与的其他纵向项目" not in table_docs[0].page_content


def test_empty_table_note_does_not_consume_following_section_heading():
    from bisheng.api.services import knowledge_imp

    doc = Document(
        page_content=(
            "表4.科研奖励\n\n"
            "| 奖项 | 分值 |\n"
            "| --- | --- |\n"
            "| 一等奖 | 100 |\n\n"
            "注：\n\n"
            "①本表用于基本科研工作量计算。\n\n"
            "②不计入科研绩效。\n\n"
            "5.学术论文分\n\n"
            "表5.学术论文分计算\n\n"
            "| 类别 | 分值 |\n"
            "| --- | --- |\n"
            "| T1 | 300 |"
        ),
        metadata={},
    )

    text_docs, table_docs = knowledge_imp._split_table_aware_documents([doc])

    text_content = "\n".join(one.page_content for one in text_docs)
    assert "5.学术论文分" in text_content
    assert len(table_docs) == 2
    assert "①本表用于基本科研工作量计算。" in table_docs[0].page_content
    assert "②不计入科研绩效。" in table_docs[0].page_content
    assert "5.学术论文分" not in table_docs[0].page_content


def test_add_file_embedding_reuses_preview_cache_without_rechunking(monkeypatch):
    from bisheng.api.services import knowledge_imp

    cache_key = "preview-cache-key"
    cached_metadata = Metadata(document_name="demo.txt", chunk_index=0, page=0).model_dump()
    vector_client = MagicMock()
    es_client = MagicMock()
    minio_client = MagicMock()
    minio_client.get_share_link_sync.return_value = "http://example.com/demo.txt"
    db_file = SimpleNamespace(
        id=7,
        file_name="demo.txt",
        object_name="original/7.txt",
        split_rule=None,
        user_id=1,
        updater_id=1,
        knowledge_id=9,
        create_time=datetime(2026, 1, 1),
        update_time=datetime(2026, 1, 2),
        parse_type="",
        remark="",
        bbox_object_name="",
    )

    class FakeRedis:
        def get(self, key):
            values = {
                f"{cache_key}_parse_type": "mineru",
                f"{cache_key}_partitions": "[]",
                f"{cache_key}_chunking_warning": "",
            }
            return values.get(key)

    monkeypatch.setattr(knowledge_imp, "file_download", lambda url: ("demo.txt", "demo.txt"))
    monkeypatch.setattr(knowledge_imp, "get_redis_client_sync", lambda: FakeRedis())
    monkeypatch.setattr(knowledge_imp.KnowledgeUtils, "get_preview_cache", lambda key: {
        "0": {"text": "cached chunk", "metadata": cached_metadata}
    })
    monkeypatch.setattr(knowledge_imp.KnowledgeUtils, "delete_preview_cache", lambda key: None)
    monkeypatch.setattr(knowledge_imp.UserDao, "get_user", lambda user_id: SimpleNamespace(user_name="tester"))
    monkeypatch.setattr(
        knowledge_imp,
        "KnowledgeFilePipeline",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("pipeline should be skipped")),
        raising=False,
    )

    knowledge_imp.add_file_embedding(
        vector_client=vector_client,
        es_client=es_client,
        minio_client=minio_client,
        db_file=db_file,
        separator=["\n"],
        separator_rule=["after"],
        chunk_size=600,
        chunk_overlap=0,
        preview_cache_key=cache_key,
        knowledge_id=9,
    )

    vector_client.add_texts.assert_called_once()
    es_client.add_texts.assert_called_once()
    assert "cached chunk" in vector_client.add_texts.call_args.kwargs["texts"][0]
    assert db_file.parse_type == "mineru"
