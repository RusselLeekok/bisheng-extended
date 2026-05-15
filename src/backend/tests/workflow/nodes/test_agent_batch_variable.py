import pytest

from bisheng.workflow.nodes.agent.agent import AgentNode


@pytest.mark.parametrize("value, expected", [
    (["a", "b"], ["a", "b"]),
    ('["a", "b"]', ["a", "b"]),
    ('{"url": "https://example.com/a.png"}', [{"url": "https://example.com/a.png"}]),
    ("plain text", ["plain text"]),
    ("", []),
])
def test_parse_batch_variable_items(value, expected):
    assert AgentNode._parse_batch_variable_items(value) == expected


def test_format_batch_variable_preserves_json_object_shape():
    assert AgentNode._format_batch_variable({"name": "毕昇"}) == '{"name": "毕昇"}'
