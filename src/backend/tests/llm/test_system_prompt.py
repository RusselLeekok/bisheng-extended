from datetime import datetime, timezone

from langchain_core.messages import HumanMessage, SystemMessage

from bisheng.llm.domain.system_prompt import (
    CURRENT_TIME_SYSTEM_PROMPT_MARKER,
    append_current_time_to_prompt,
    build_current_time_system_prompt,
    contains_current_time_prompt_text,
    merge_current_time_system_prompt,
    messages_contain_current_time_prompt,
)

CURRENT_TIME = "\u5f53\u524d\u65f6\u95f4\uff1a2026-05-22 09:02:03 Asia/Shanghai"
USER_QUESTION = "\u7528\u6237\u95ee\u9898"
BUSINESS_RULE = "\u4e1a\u52a1\u89c4\u5219"


def test_build_current_time_system_prompt_uses_shanghai_time():
    prompt = build_current_time_system_prompt(datetime(2026, 5, 22, 1, 2, 3, tzinfo=timezone.utc))

    assert prompt == CURRENT_TIME


def test_merge_current_time_system_prompt_inserts_system_message():
    messages = merge_current_time_system_prompt([HumanMessage(content="hello")])

    assert isinstance(messages[0], SystemMessage)
    assert contains_current_time_prompt_text(messages[0].content)
    assert "Asia/Shanghai" in messages[0].content
    assert messages[0].additional_kwargs[CURRENT_TIME_SYSTEM_PROMPT_MARKER] is True
    assert isinstance(messages[1], HumanMessage)


def test_merge_current_time_system_prompt_merges_existing_system_message():
    messages = merge_current_time_system_prompt([
        SystemMessage(content=BUSINESS_RULE),
        HumanMessage(content="hello"),
    ])

    assert len(messages) == 2
    assert contains_current_time_prompt_text(messages[0].content)
    assert messages[0].content.endswith(BUSINESS_RULE)
    assert messages[0].additional_kwargs[CURRENT_TIME_SYSTEM_PROMPT_MARKER] is True


def test_merge_current_time_system_prompt_does_not_duplicate():
    messages = merge_current_time_system_prompt([SystemMessage(content=BUSINESS_RULE)])
    messages = merge_current_time_system_prompt(messages)

    assert len(messages[0].content.split("\n\n")) == 2


def test_append_current_time_to_prompt_prepends_time_context():
    prompt = append_current_time_to_prompt(USER_QUESTION, CURRENT_TIME)

    assert prompt == f"{CURRENT_TIME}\n\n{USER_QUESTION}"


def test_messages_contain_current_time_prompt_detects_text_content():
    assert messages_contain_current_time_prompt([HumanMessage(content=f"{CURRENT_TIME}\n\n{USER_QUESTION}")])
    assert not messages_contain_current_time_prompt([HumanMessage(content=USER_QUESTION)])
