import asyncio

from bisheng.api.v1 import workstation as workstation_api
from bisheng.api.v1.schema.chat_schema import UseKnowledgeBaseParam


class FakeLoginUser:
    user_id = 7
    user_name = "tester"


class FakeDoc:
    page_content = "matched knowledge content"
    metadata = {"source": "manual.md"}


def test_iterative_query_knowledge_context_emits_progress(monkeypatch):
    async def fake_load_history(**kwargs):
        return []

    plans = [
        (True, "制度报销标准", "缺少报销标准"),
        (False, "", "sufficient_context"),
    ]

    async def fake_plan_next_knowledge_search(**kwargs):
        return plans.pop(0)

    async def fake_query_chunks_from_db(*args, **kwargs):
        return [
            "[file name]:manual.md\n[file content begin]\nmatched knowledge content\n[file content end]\n"
        ], [FakeDoc()]

    monkeypatch.setattr(workstation_api, "_load_knowledge_planner_history", fake_load_history)
    monkeypatch.setattr(workstation_api, "_plan_next_knowledge_search", fake_plan_next_knowledge_search)
    monkeypatch.setattr(workstation_api.WorkStationService, "queryChunksFromDB", fake_query_chunks_from_db)

    progress = []

    async def on_progress(message: str):
        progress.append(message)

    context, docs = asyncio.run(workstation_api._iterative_query_knowledge_context(
        llm=object(),
        conversation_id="chat-1",
        question="报销标准是什么？",
        use_knowledge_param=UseKnowledgeBaseParam(organization_knowledge_ids=[1]),
        login_user=FakeLoginUser(),
        max_rounds=2,
        on_progress=on_progress,
    ))

    assert "📚 正在检索知识库...\n   关键词: \"制度报销标准\"\n   理由: 缺少报销标准\n" in progress
    assert "📚 知识库检索结束...\n   理由: 当前上下文信息已足够，无需继续检索知识库\n" in progress
    assert not any("召回" in message or "去重" in message for message in progress)
    assert "制度报销标准" in context
    assert "matched knowledge content" in context
    assert len(docs) == 1
    assert docs[0].page_content == "matched knowledge content"


def test_iterative_query_knowledge_context_reports_empty_recall(monkeypatch):
    async def fake_load_history(**kwargs):
        return []

    async def fake_plan_next_knowledge_search(**kwargs):
        return True, "不存在的知识点", "需要确认是否有资料"

    async def fake_query_chunks_from_db(*args, **kwargs):
        return [], None

    monkeypatch.setattr(workstation_api, "_load_knowledge_planner_history", fake_load_history)
    monkeypatch.setattr(workstation_api, "_plan_next_knowledge_search", fake_plan_next_knowledge_search)
    monkeypatch.setattr(workstation_api.WorkStationService, "queryChunksFromDB", fake_query_chunks_from_db)

    progress = []

    async def on_progress(message: str):
        progress.append(message)

    context, docs = asyncio.run(workstation_api._iterative_query_knowledge_context(
        llm=object(),
        conversation_id="chat-1",
        question="不存在的知识点是什么？",
        use_knowledge_param=UseKnowledgeBaseParam(organization_knowledge_ids=[1]),
        login_user=FakeLoginUser(),
        max_rounds=1,
        on_progress=on_progress,
    ))

    assert "📚 正在检索知识库...\n   关键词: \"不存在的知识点\"\n   理由: 需要确认是否有资料\n" in progress
    assert "📚 知识库检索结束...\n   理由: 已达到最大检索轮次\n" in progress
    assert not any("召回" in message or "去重" in message for message in progress)
    assert context == ""
    assert docs is None


def test_iterative_query_knowledge_context_hides_meta_reason(monkeypatch):
    async def fake_load_history(**kwargs):
        return []

    async def fake_plan_next_knowledge_search(**kwargs):
        return (
            True,
            "项目绩效计算规则",
            "注：实际上助手已回答，但根据指令“如果已保存的知识库上下文只覆盖了一部分信息点...必须返回need_search=true”，且当前提供的“已保存的知识库上下文”为“无”。",
        )

    async def fake_query_chunks_from_db(*args, **kwargs):
        return [], None

    monkeypatch.setattr(workstation_api, "_load_knowledge_planner_history", fake_load_history)
    monkeypatch.setattr(workstation_api, "_plan_next_knowledge_search", fake_plan_next_knowledge_search)
    monkeypatch.setattr(workstation_api.WorkStationService, "queryChunksFromDB", fake_query_chunks_from_db)

    progress = []

    async def on_progress(message: str):
        progress.append(message)

    asyncio.run(workstation_api._iterative_query_knowledge_context(
        llm=object(),
        conversation_id="chat-1",
        question="项目绩效怎么算？",
        use_knowledge_param=UseKnowledgeBaseParam(organization_knowledge_ids=[1]),
        login_user=FakeLoginUser(),
        max_rounds=1,
        on_progress=on_progress,
    ))

    assert "📚 正在检索知识库...\n   关键词: \"项目绩效计算规则\"\n   理由: 需要补充知识库信息\n" in progress
    assert not any("根据指令" in message or "已保存的知识库上下文" in message or "need_search" in message for message in progress)
