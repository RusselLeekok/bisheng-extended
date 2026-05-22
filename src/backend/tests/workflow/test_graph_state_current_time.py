from langchain.memory import ConversationBufferWindowMemory
from langchain_core.messages import HumanMessage

from bisheng.workflow.graph.graph_state import GraphState

USER_INPUT = "\u7528\u6237\u8f93\u5165"
FIRST_TURN = "\u7b2c\u4e00\u8f6e"
SECOND_TURN = "\u7b2c\u4e8c\u8f6e"


def test_consume_current_time_prompt_only_once_and_updates_history():
    state = GraphState(
        history_memory=ConversationBufferWindowMemory(k=10),
    )
    state.history_memory.chat_memory.add_messages([HumanMessage(content=USER_INPUT)])

    first_prompt = state.consume_current_time_prompt()
    second_prompt = state.consume_current_time_prompt()

    assert first_prompt.startswith("\u5f53\u524d\u65f6\u95f4\uff1a")
    assert "Asia/Shanghai" in first_prompt
    assert second_prompt == ""
    assert state.history_memory.chat_memory.messages[-1].content.startswith(first_prompt)
    assert state.history_memory.chat_memory.messages[-1].content.endswith(USER_INPUT)


def test_new_human_context_does_not_reset_current_time_prompt_consumption():
    state = GraphState(
        history_memory=ConversationBufferWindowMemory(k=10),
    )
    state.save_context(FIRST_TURN, "human")
    state.consume_current_time_prompt()

    state.save_context(SECOND_TURN, "human")

    assert state.consume_current_time_prompt() == ""
    assert not state.history_memory.chat_memory.messages[-1].content.startswith("\u5f53\u524d\u65f6\u95f4\uff1a")
