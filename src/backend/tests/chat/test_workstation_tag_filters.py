import asyncio
from types import SimpleNamespace

from bisheng.api.services.workstation import workstation as workstation_module
from bisheng.api.services.workstation.workstation import WorkStationService
from bisheng.api.v1.schema.chat_schema import UseKnowledgeBaseParam


class FakeLoginUser:
    user_id = 7
    user_name = "tester"


class FakeDoc:
    page_content = "matched content"
    metadata = {"source": "contract.md"}


class FakeMultiRetriever:
    def __init__(self, vectors, search_kwargs, finally_k):
        self.vectors = vectors
        self.search_kwargs = search_kwargs
        self.finally_k = finally_k


class FakeKnowledgeRetrieverTool:
    def __init__(self, vector_retriever=None, elastic_retriever=None, rerank=None, **kwargs):
        self.vector_retriever = vector_retriever
        self.elastic_retriever = elastic_retriever
        self.rerank = rerank
        self.kwargs = kwargs

    async def ainvoke(self, payload):
        self.kwargs["query"] = payload["query"]
        return [FakeDoc()]


def fake_knowledge_settings():
    search_settings = SimpleNamespace(result_count=3, candidate_count=10)
    retrieval = SimpleNamespace(
        vector_search=search_settings,
        keyword_search=search_settings,
        merged_result_count=5,
        rerank_enabled=False,
        rerank_model=None,
        max_content=1000,
        as_tool_kwargs=lambda: {},
    )
    return SimpleNamespace(retrieval=retrieval)


def test_extract_tag_filters_removes_hash_tag_and_deduplicates():
    cleaned, tag_names = WorkStationService._extract_tag_filters("请总结 #合同 风险 #合同")

    assert "#合同" not in cleaned
    assert tag_names == ["合同"]


def test_query_chunks_applies_tag_file_filters(monkeypatch):
    captured = {}

    async def fake_resolve_tag_filter_file_ids(cls, knowledge_ids, tag_names, login_user):
        captured["resolved_knowledge_ids"] = knowledge_ids
        captured["tag_names"] = tag_names
        return {1: [101], 2: [202, 203]}

    async def fake_get_multi_knowledge_vectorstore(invoke_user_id, knowledge_ids, user_name):
        captured["vectorstore_knowledge_ids"] = knowledge_ids
        return {
            1: {"milvus": "milvus-1", "es": "es-1"},
            2: {"milvus": "milvus-2", "es": "es-2"},
        }

    class CapturingKnowledgeRetrieverTool(FakeKnowledgeRetrieverTool):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            captured["tool"] = self

    monkeypatch.setattr(WorkStationService, "_resolve_tag_filter_file_ids", classmethod(fake_resolve_tag_filter_file_ids))
    monkeypatch.setattr(workstation_module.KnowledgeRag, "get_multi_knowledge_vectorstore", fake_get_multi_knowledge_vectorstore)
    monkeypatch.setattr(workstation_module, "MultiRetriever", FakeMultiRetriever)
    monkeypatch.setattr(workstation_module, "KnowledgeRetrieverTool", CapturingKnowledgeRetrieverTool)
    monkeypatch.setattr(type(workstation_module.bisheng_settings), "get_knowledge", lambda self: fake_knowledge_settings())

    results, docs = asyncio.run(WorkStationService.queryChunksFromDB(
        "请总结 #合同 风险",
        UseKnowledgeBaseParam(organization_knowledge_ids=[1, 2]),
        500,
        FakeLoginUser(),
    ))

    assert captured["tag_names"] == ["合同"]
    assert captured["resolved_knowledge_ids"] == [1, 2]
    assert captured["vectorstore_knowledge_ids"] == [1, 2]
    assert captured["tool"].kwargs["query"].replace("  ", " ") == "请总结 风险"
    assert captured["tool"].vector_retriever.search_kwargs == [
        {"k": 3, "param": {"ef": 10}, "expr": "document_id in [101]"},
        {"k": 3, "param": {"ef": 10}, "expr": "document_id in [202, 203]"},
    ]
    assert captured["tool"].elastic_retriever.search_kwargs == [
        {"k": 3, "filter": [{"terms": {"metadata.document_id": [101]}}]},
        {"k": 3, "filter": [{"terms": {"metadata.document_id": [202, 203]}}]},
    ]
    assert results == ["[file name]:contract.md\n[file content begin]\nmatched content\n[file content end]\n"]
    assert len(docs) == 1
    assert docs[0].page_content == "matched content"


def test_query_chunks_prefers_selected_tag_ids(monkeypatch):
    captured = {}

    async def fake_resolve_tag_filter_file_ids(cls, knowledge_ids, tag_names, login_user):
        captured["name_resolver_called"] = True
        return {}

    async def fake_resolve_tag_filter_file_ids_by_ids(cls, knowledge_ids, tag_ids, login_user):
        captured["resolved_knowledge_ids"] = knowledge_ids
        captured["tag_ids"] = tag_ids
        return {1: [101]}

    async def fake_get_multi_knowledge_vectorstore(invoke_user_id, knowledge_ids, user_name):
        captured["vectorstore_knowledge_ids"] = knowledge_ids
        return {1: {"milvus": "milvus-1", "es": "es-1"}}

    class CapturingKnowledgeRetrieverTool(FakeKnowledgeRetrieverTool):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            captured["tool"] = self

    monkeypatch.setattr(WorkStationService, "_resolve_tag_filter_file_ids", classmethod(fake_resolve_tag_filter_file_ids))
    monkeypatch.setattr(WorkStationService, "_resolve_tag_filter_file_ids_by_ids", classmethod(fake_resolve_tag_filter_file_ids_by_ids))
    monkeypatch.setattr(workstation_module.KnowledgeRag, "get_multi_knowledge_vectorstore", fake_get_multi_knowledge_vectorstore)
    monkeypatch.setattr(workstation_module, "MultiRetriever", FakeMultiRetriever)
    monkeypatch.setattr(workstation_module, "KnowledgeRetrieverTool", CapturingKnowledgeRetrieverTool)
    monkeypatch.setattr(type(workstation_module.bisheng_settings), "get_knowledge", lambda self: fake_knowledge_settings())

    results, docs = asyncio.run(WorkStationService.queryChunksFromDB(
        "plain query",
        UseKnowledgeBaseParam(organization_knowledge_ids=[1], selected_tag_ids=[501]),
        500,
        FakeLoginUser(),
    ))

    assert captured.get("name_resolver_called") is None
    assert captured["tag_ids"] == [501]
    assert captured["resolved_knowledge_ids"] == [1]
    assert captured["vectorstore_knowledge_ids"] == [1]
    assert captured["tool"].kwargs["query"] == "plain query"
    assert captured["tool"].vector_retriever.search_kwargs == [
        {"k": 3, "param": {"ef": 10}, "expr": "document_id in [101]"},
    ]
    assert results == ["[file name]:contract.md\n[file content begin]\nmatched content\n[file content end]\n"]
    assert len(docs) == 1


def test_query_chunks_returns_empty_when_tag_matches_no_files(monkeypatch):
    captured = {"vectorstore_called": False}

    async def fake_resolve_tag_filter_file_ids(cls, knowledge_ids, tag_names, login_user):
        return {}

    async def fake_get_multi_knowledge_vectorstore(*args, **kwargs):
        captured["vectorstore_called"] = True
        return {}

    monkeypatch.setattr(WorkStationService, "_resolve_tag_filter_file_ids", classmethod(fake_resolve_tag_filter_file_ids))
    monkeypatch.setattr(workstation_module.KnowledgeRag, "get_multi_knowledge_vectorstore", fake_get_multi_knowledge_vectorstore)

    results, docs = asyncio.run(WorkStationService.queryChunksFromDB(
        "请总结 #不存在 风险",
        UseKnowledgeBaseParam(organization_knowledge_ids=[1]),
        500,
        FakeLoginUser(),
    ))

    assert results == []
    assert docs is None
    assert captured["vectorstore_called"] is False
