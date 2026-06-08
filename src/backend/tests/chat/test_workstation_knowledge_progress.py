import asyncio
from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage

from bisheng.api.v1 import workstation as workstation_api
from bisheng.api.v1.schema.chat_schema import APIChatCompletion, UseKnowledgeBaseParam


class FakeLoginUser:
    user_id = 7
    user_name = "tester"


class FakeDoc:
    page_content = "matched knowledge content"
    metadata = {"source": "manual.md"}


def _ws_config(*, tool_calling: bool = True, web_search: bool = False, knowledge_base: bool = True):
    return SimpleNamespace(
        toolCalling=SimpleNamespace(enabled=tool_calling),
        webSearch=SimpleNamespace(enabled=web_search),
        knowledgeBase=SimpleNamespace(enabled=knowledge_base),
    )


def _chat_data(**kwargs):
    data = {
        "clientTimestamp": "2026-06-05T00:00:00",
        "model": "1",
        "text": "报销标准是什么？",
    }
    data.update(kwargs)
    return APIChatCompletion(**data)


def test_tool_calling_enabled_for_available_tools():
    assert workstation_api._tool_calling_enabled(
        _ws_config(knowledge_base=True),
        _chat_data(use_knowledge_base=UseKnowledgeBaseParam(organization_knowledge_ids=[1])),
    )
    assert workstation_api._tool_calling_enabled(
        _ws_config(web_search=True, knowledge_base=False),
        _chat_data(search_enabled=True),
    )
    assert workstation_api._tool_calling_enabled(
        _ws_config(web_search=True, knowledge_base=True),
        _chat_data(
            search_enabled=True,
            use_knowledge_base=UseKnowledgeBaseParam(organization_knowledge_ids=[1]),
        ),
    )
    assert not workstation_api._tool_calling_enabled(
        _ws_config(web_search=False, knowledge_base=False),
        _chat_data(),
    )
    assert not workstation_api._tool_calling_enabled(
        _ws_config(knowledge_base=True),
        _chat_data(
            files=[{"filename": "manual.pdf"}],
            use_knowledge_base=UseKnowledgeBaseParam(organization_knowledge_ids=[1]),
        ),
    )


def test_tool_calling_disabled_when_config_disabled():
    assert not workstation_api._tool_calling_enabled(
        _ws_config(tool_calling=False, knowledge_base=True),
        _chat_data(use_knowledge_base=UseKnowledgeBaseParam(organization_knowledge_ids=[1])),
    )


def test_knowledge_tool_prompt_enabled_requires_selected_knowledge_and_config():
    assert workstation_api._knowledge_tool_prompt_enabled(
        _ws_config(knowledge_base=True),
        _chat_data(use_knowledge_base=UseKnowledgeBaseParam(organization_knowledge_ids=[1])),
    )
    assert not workstation_api._knowledge_tool_prompt_enabled(
        _ws_config(knowledge_base=False),
        _chat_data(use_knowledge_base=UseKnowledgeBaseParam(organization_knowledge_ids=[1])),
    )
    assert not workstation_api._knowledge_tool_prompt_enabled(
        _ws_config(knowledge_base=True),
        _chat_data(),
    )


def test_tool_calling_prompt_hint_mentions_both_registered_search_tools():
    hint = workstation_api._tool_calling_prompt_hint(
        _ws_config(web_search=True, knowledge_base=True),
        _chat_data(
            search_enabled=True,
            use_knowledge_base=UseKnowledgeBaseParam(organization_knowledge_ids=[1]),
        ),
    )

    assert "用户已勾选知识库" in hint
    assert "优先依据已选知识库回答" in hint
    assert "应先调用 knowledge_search" in hint
    assert "不要仅凭模型知识直接回答" in hint
    assert "knowledge_search" in hint
    assert "web_search" in hint
    assert "组合调用" in hint
    assert hint != "使用知识库检索"


def test_tool_calling_prompt_hint_is_specific_for_single_search_tool():
    knowledge_hint = workstation_api._tool_calling_prompt_hint(
        _ws_config(web_search=True, knowledge_base=True),
        _chat_data(use_knowledge_base=UseKnowledgeBaseParam(organization_knowledge_ids=[1])),
    )
    web_hint = workstation_api._tool_calling_prompt_hint(
        _ws_config(web_search=True, knowledge_base=True),
        _chat_data(search_enabled=True),
    )

    assert "knowledge_search" in knowledge_hint
    assert "用户已勾选知识库" in knowledge_hint
    assert "应先调用 knowledge_search" in knowledge_hint
    assert "只有确认问题与知识库无关时才可不调用" in knowledge_hint
    assert "web_search" not in knowledge_hint
    assert "web_search" in web_hint
    assert "knowledge_search" not in web_hint


def test_knowledge_iterative_prompt_requires_complementary_queries():
    prompt = workstation_api._render_knowledge_iterative_search_prompt(
        history="用户：报销标准是什么？",
        searched_queries=["报销标准"],
        knowledge_context="已有上下文",
        question="报销标准是什么？",
        max_rounds=6,
    )

    assert "更具体、互补" in prompt
    assert "严禁重复、近义复述" in prompt
    assert "无法生成新的具体互补 query" in prompt
    assert "写法参考联网检索" in prompt
    assert "避免机械套用“已有/缺少”模板" in prompt
    assert "已执行的知识库检索" in prompt
    assert "1. 已检索" in prompt
    assert "reason 不得写“尚未查询任何知识库”" in prompt
    assert "是否在 query 中加入时间必须先判断" in prompt
    assert "时效性条件" in prompt
    assert "普通概念、规则、定义、计算口径查询不要强行加入当前日期" in prompt
    assert "本轮已拒绝的重复检索词" in prompt
    assert "必须先把它拆分或改写成更具体、互补的关键词组合" in prompt
    assert "本轮已拒绝的停止理由" in prompt
    assert "如果 reason 中出现“还需、还需要、需要补、缺少、缺失、未明确、未确认、未覆盖、补齐、补充、无法得出”等未完成含义" in prompt
    assert "need_search=false 时 query 必须为 \"\"" in prompt
    assert "如果已达到 6 轮查询，必须返回 need_search=false" in prompt
    assert "继续检索难以获得新的有效补充，不得写“信息已足够”" in prompt
    assert "不得把第二种情况描述成“信息已足够”" in prompt
    assert "query 不得包含“资料、信息、内容、相关、介绍、说明”等空泛词作为主要检索意图" in prompt
    assert "报销标准" in prompt


def test_format_knowledge_search_reason_keeps_natural_language_info():
    reason = workstation_api._format_knowledge_search_reason(
        "当前已找到报销范围，还需要补齐各级别金额上限"
    )

    assert reason == "当前已找到报销范围，还需要补齐各级别金额上限"


def test_format_knowledge_search_reason_hides_conflicting_unsearched_reason():
    reason = workstation_api._format_knowledge_search_reason(
        "尚未查询任何知识库，需要获取2026年6月5日280万横向对应的具体得分数据",
        searched_count=1,
    )

    assert reason == "需要继续补充知识库信息"


def test_knowledge_stop_reason_indicates_missing_info():
    assert workstation_api._knowledge_stop_reason_indicates_missing_info(
        "还需补齐对应的项目经费分（按每万元分值计算）以得出总分"
    )
    assert not workstation_api._knowledge_stop_reason_indicates_missing_info(
        "当前上下文信息已足够，无需继续检索知识库"
    )


def test_daily_tool_calling_registers_knowledge_search_and_returns_sources(monkeypatch):
    captured = {}

    async def fake_iterative_query_knowledge_context(**kwargs):
        captured["question"] = kwargs["question"]
        captured["use_knowledge_param"] = kwargs["use_knowledge_param"]
        await kwargs["on_progress"]("📚 正在检索知识库...\n   关键词: \"制度报销标准\"\n")
        return "knowledge context", [FakeDoc()]

    monkeypatch.setattr(
        workstation_api,
        "_iterative_query_knowledge_context",
        fake_iterative_query_knowledge_context,
    )

    class FakeToolCallingLLM:
        def __init__(self):
            self.calls = 0
            self.tool_names = []

        def bind_tools(self, tools):
            self.tool_names = [tool.name for tool in tools]
            return self

        async def ainvoke(self, messages):
            if self.calls == 0:
                self.calls += 1
                return AIMessage(
                    content="",
                    tool_calls=[{
                        "name": "knowledge_search",
                        "args": {"query": "制度报销标准"},
                        "id": "tool-call-1",
                    }],
                )
            return AIMessage(content="最终回答")

    llm = FakeToolCallingLLM()
    data = _chat_data(use_knowledge_base=UseKnowledgeBaseParam(organization_knowledge_ids=[1]))

    async def collect_events():
        events = []
        async for event in workstation_api._run_daily_tool_calling(
            llm=llm,
            inputs=[HumanMessage(content=data.text)],
            data=data,
            ws_config=_ws_config(knowledge_base=True),
            login_user=FakeLoginUser(),
            max_token=6000,
            conversation_id="chat-1",
        ):
            events.append(event)
        return events

    events = asyncio.run(collect_events())
    metadata = [value for event_type, value in events if event_type == "metadata"][0]

    assert "knowledge_search" in llm.tool_names
    assert captured["question"] == "制度报销标准"
    assert captured["use_knowledge_param"].organization_knowledge_ids == [1]
    assert metadata[1][0].page_content == "matched knowledge content"
    assert any(event_type == "text" and value == "最终回答" for event_type, value in events)
    assert any(
        event_type == "reasoning" and "正在检索知识库" in value
        for event_type, value in events
    )


def test_iterative_query_knowledge_context_emits_progress(monkeypatch):
    async def fake_load_history(**kwargs):
        return []

    async def fake_rewrite_knowledge_query(**kwargs):
        return kwargs["question"]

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
    monkeypatch.setattr(workstation_api, "_rewrite_knowledge_query", fake_rewrite_knowledge_query)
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

    assert "📚 正在检索知识库...\n   关键词: \"制度报销标准\"\n   原因: 缺少报销标准\n" in progress
    assert "📚 知识库检索结束...\n   原因: 当前上下文信息已足够，无需继续检索知识库\n" in progress
    assert not any("召回" in message or "去重" in message for message in progress)
    assert "制度报销标准" in context
    assert "matched knowledge content" in context
    assert len(docs) == 1
    assert docs[0].page_content == "matched knowledge content"


def test_iterative_query_knowledge_context_rewrites_before_planning(monkeypatch):
    captured = {}

    async def fake_load_history(**kwargs):
        return [HumanMessage(content="横向项目经费测评分数规则")]

    async def fake_rewrite_knowledge_query(**kwargs):
        captured["rewrite_question"] = kwargs["question"]
        captured["rewrite_max_input_tokens"] = kwargs["max_input_tokens"]
        return "280万横向测评对应分数"

    async def fake_plan_next_knowledge_search(**kwargs):
        captured["plan_question"] = kwargs["question"]
        return True, kwargs["question"], "当前已确认横向项目实体，还需要补齐280万对应分数"

    async def fake_query_chunks_from_db(question, *args, **kwargs):
        captured["db_question"] = question
        return [
            "[file name]:score.md\n[file content begin]\n280万横向对应12分\n[file content end]\n"
        ], [FakeDoc()]

    monkeypatch.setattr(workstation_api, "_load_knowledge_planner_history", fake_load_history)
    monkeypatch.setattr(workstation_api, "_rewrite_knowledge_query", fake_rewrite_knowledge_query)
    monkeypatch.setattr(workstation_api, "_plan_next_knowledge_search", fake_plan_next_knowledge_search)
    monkeypatch.setattr(workstation_api.WorkStationService, "queryChunksFromDB", fake_query_chunks_from_db)

    context, _ = asyncio.run(workstation_api._iterative_query_knowledge_context(
        llm=object(),
        conversation_id="chat-1",
        question="280万横向多少分",
        use_knowledge_param=UseKnowledgeBaseParam(organization_knowledge_ids=[1]),
        login_user=FakeLoginUser(),
        max_rounds=1,
        max_input_tokens=4096,
    ))

    assert captured["rewrite_question"] == "280万横向多少分"
    assert captured["rewrite_max_input_tokens"] == 4096
    assert captured["plan_question"] == "280万横向测评对应分数"
    assert captured["db_question"] == "280万横向测评对应分数"
    assert "280万横向对应12分" in context


def test_iterative_query_knowledge_context_replans_duplicate_query(monkeypatch):
    async def fake_load_history(**kwargs):
        return []

    async def fake_rewrite_knowledge_query(**kwargs):
        return kwargs["question"]

    plans = [
        (True, "横向项目评分规则", "需要确认评分规则"),
        (True, "横向项目评分规则", "需要继续补充评分细则"),
        (True, "横向项目280万经费评分计算口径", "需要补查280万对应的计算口径"),
        (False, "", "sufficient_context"),
    ]
    rejected_snapshots = []

    async def fake_plan_next_knowledge_search(**kwargs):
        rejected_snapshots.append(list(kwargs.get("rejected_duplicate_queries") or []))
        return plans.pop(0)

    executed_queries = []

    async def fake_query_chunks_from_db(question, *args, **kwargs):
        executed_queries.append(question)
        return [
            f"[file name]:score.md\n[file content begin]\n{question} 命中内容\n[file content end]\n"
        ], [FakeDoc()]

    monkeypatch.setattr(workstation_api, "_load_knowledge_planner_history", fake_load_history)
    monkeypatch.setattr(workstation_api, "_rewrite_knowledge_query", fake_rewrite_knowledge_query)
    monkeypatch.setattr(workstation_api, "_plan_next_knowledge_search", fake_plan_next_knowledge_search)
    monkeypatch.setattr(workstation_api.WorkStationService, "queryChunksFromDB", fake_query_chunks_from_db)

    context, _ = asyncio.run(workstation_api._iterative_query_knowledge_context(
        llm=object(),
        conversation_id="chat-1",
        question="280万横向多少分",
        use_knowledge_param=UseKnowledgeBaseParam(organization_knowledge_ids=[1]),
        login_user=FakeLoginUser(),
        max_rounds=3,
    ))

    assert executed_queries == ["横向项目评分规则", "横向项目280万经费评分计算口径"]
    assert rejected_snapshots[2] == ["横向项目评分规则"]
    assert "横向项目280万经费评分计算口径 命中内容" in context


def test_iterative_query_knowledge_context_replans_inconsistent_stop_reason(monkeypatch):
    async def fake_load_history(**kwargs):
        return []

    async def fake_rewrite_knowledge_query(**kwargs):
        return kwargs["question"]

    plans = [
        (True, "厦门理工学院横向项目杰出级别", "需要确认杰出级别分值"),
        (False, "", "还需补齐对应的项目经费分（按每万元分值计算）以得出总分"),
        (True, "厦门理工学院横向项目经费分每万元分值", "需要补查经费分计算口径"),
        (False, "", "sufficient_context"),
    ]
    rejected_stop_snapshots = []

    async def fake_plan_next_knowledge_search(**kwargs):
        rejected_stop_snapshots.append(list(kwargs.get("rejected_stop_reasons") or []))
        return plans.pop(0)

    executed_queries = []

    async def fake_query_chunks_from_db(question, *args, **kwargs):
        executed_queries.append(question)
        return [
            f"[file name]:score.md\n[file content begin]\n{question} 命中内容\n[file content end]\n"
        ], [FakeDoc()]

    monkeypatch.setattr(workstation_api, "_load_knowledge_planner_history", fake_load_history)
    monkeypatch.setattr(workstation_api, "_rewrite_knowledge_query", fake_rewrite_knowledge_query)
    monkeypatch.setattr(workstation_api, "_plan_next_knowledge_search", fake_plan_next_knowledge_search)
    monkeypatch.setattr(workstation_api.WorkStationService, "queryChunksFromDB", fake_query_chunks_from_db)

    context, _ = asyncio.run(workstation_api._iterative_query_knowledge_context(
        llm=object(),
        conversation_id="chat-1",
        question="280万横向多少分",
        use_knowledge_param=UseKnowledgeBaseParam(organization_knowledge_ids=[1]),
        login_user=FakeLoginUser(),
        max_rounds=3,
    ))

    assert executed_queries == [
        "厦门理工学院横向项目杰出级别",
        "厦门理工学院横向项目经费分每万元分值",
    ]
    assert rejected_stop_snapshots[2] == ["还需补齐对应的项目经费分（按每万元分值计算）以得出总分"]
    assert "厦门理工学院横向项目经费分每万元分值 命中内容" in context


def test_iterative_query_knowledge_context_reports_empty_recall(monkeypatch):
    async def fake_load_history(**kwargs):
        return []

    async def fake_rewrite_knowledge_query(**kwargs):
        return kwargs["question"]

    async def fake_plan_next_knowledge_search(**kwargs):
        return True, "不存在的知识点", "需要确认是否有资料"

    async def fake_query_chunks_from_db(*args, **kwargs):
        return [], None

    monkeypatch.setattr(workstation_api, "_load_knowledge_planner_history", fake_load_history)
    monkeypatch.setattr(workstation_api, "_rewrite_knowledge_query", fake_rewrite_knowledge_query)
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

    assert "📚 正在检索知识库...\n   关键词: \"不存在的知识点\"\n   原因: 需要确认是否有资料\n" in progress
    assert "📚 知识库检索结束...\n   原因: 已达到最大检索轮次\n" in progress
    assert not any("召回" in message or "去重" in message for message in progress)
    assert context == ""
    assert docs is None


def test_iterative_query_knowledge_context_hides_meta_reason(monkeypatch):
    async def fake_load_history(**kwargs):
        return []

    async def fake_rewrite_knowledge_query(**kwargs):
        return kwargs["question"]

    async def fake_plan_next_knowledge_search(**kwargs):
        return (
            True,
            "项目绩效计算规则",
            "注：实际上助手已回答，但根据指令“如果已保存的知识库上下文只覆盖了一部分信息点...必须返回need_search=true”，且当前提供的“已保存的知识库上下文”为“无”。",
        )

    async def fake_query_chunks_from_db(*args, **kwargs):
        return [], None

    monkeypatch.setattr(workstation_api, "_load_knowledge_planner_history", fake_load_history)
    monkeypatch.setattr(workstation_api, "_rewrite_knowledge_query", fake_rewrite_knowledge_query)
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

    assert "📚 正在检索知识库...\n   关键词: \"项目绩效计算规则\"\n   原因: 需要补充知识库信息\n" in progress
    assert not any("根据指令" in message or "已保存的知识库上下文" in message or "need_search" in message for message in progress)
