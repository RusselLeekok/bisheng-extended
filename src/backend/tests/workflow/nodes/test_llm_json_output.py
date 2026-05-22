import pytest

from bisheng.workflow.nodes.llm.llm import LLMNode


def test_parse_json_output_object():
    assert LLMNode.parse_json_output('{"name": "bisheng", "score": 1}') == [{
        "name": "bisheng",
        "score": 1,
    }]


def test_parse_json_output_array():
    assert LLMNode.parse_json_output('[{"name": "bisheng"}]') == [{"name": "bisheng"}]


def test_parse_json_output_json_fenced_block():
    assert LLMNode.parse_json_output('```json\n{"name": "bisheng"}\n```') == [{
        "name": "bisheng",
    }]


def test_parse_json_output_plain_fenced_block():
    assert LLMNode.parse_json_output('```\n[{"name": "bisheng"}]\n```') == [{"name": "bisheng"}]


@pytest.mark.parametrize("content, expected", [
    ("", []),
    ("not json", ["not json"]),
    ('"text"', ["text"]),
    ("1", [1]),
    ("null", [None]),
])
def test_parse_json_output_always_returns_list(content, expected):
    assert LLMNode.parse_json_output(content) == expected


@pytest.mark.parametrize("value, expected", [
    (["a", "b"], ["a", "b"]),
    ('["a", "b"]', ["a", "b"]),
    ('{"url": "https://example.com/a.png"}', [{"url": "https://example.com/a.png"}]),
    ("plain text", ["plain text"]),
    ("", []),
])
def test_parse_batch_variable_items(value, expected):
    assert LLMNode._parse_batch_variable_items(value) == expected


def test_structured_output_prompt_keeps_json_instruction_last():
    node = object.__new__(LLMNode)
    node._output_format = "json"

    system = node._append_json_output_prompt("当前时间：2026-05-22 09:02:03 Asia/Shanghai\n\n业务规则")

    assert system.startswith("当前时间：")
    assert "业务规则" in system
    assert system.endswith(LLMNode.JSON_OUTPUT_PROMPT)


def test_format_batch_variable_preserves_json_object_shape():
    assert LLMNode._format_batch_variable({"name": "毕昇"}) == '{"name": "毕昇"}'
