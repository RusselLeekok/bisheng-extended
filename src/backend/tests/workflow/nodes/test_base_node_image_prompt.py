from langchain_core.messages import HumanMessage

from bisheng.workflow.nodes.base import BaseNode


class DummyNode(BaseNode):
    def _run(self, unique_id: str):
        return {}

    def route_node(self, state: dict) -> str:
        return ''


def test_normalize_image_inputs_supports_single_url():
    assert BaseNode._normalize_image_inputs('https://example.com/a.png') == [
        'https://example.com/a.png'
    ]


def test_normalize_image_inputs_keeps_complete_url_with_comma():
    url = 'https://img0.baidu.com/it/u=3888816241,19414596&fm=253&fmt=auto'
    assert BaseNode._normalize_image_inputs(url, rich_url_inputs=True) == [url]


def test_normalize_image_inputs_does_not_extract_multiple_urls_by_default():
    assert BaseNode._normalize_image_inputs(
        'first https://example.com/a.png, second https://example.com/b.jpg'
    ) == ['first https://example.com/a.png, second https://example.com/b.jpg']


def test_normalize_image_inputs_extracts_multiple_urls_from_text_when_enabled():
    assert BaseNode._normalize_image_inputs(
        'first https://example.com/a.png, second https://example.com/b.jpg',
        rich_url_inputs=True,
    ) == ['https://example.com/a.png', 'https://example.com/b.jpg']


def test_normalize_image_inputs_supports_json_object_when_enabled():
    assert BaseNode._normalize_image_inputs(
        '{"image_url": ["https://example.com/a.png", "https://example.com/b.jpg"]}',
        rich_url_inputs=True,
    ) == ['https://example.com/a.png', 'https://example.com/b.jpg']


def test_normalize_image_inputs_does_not_parse_json_object_by_default():
    image_value = '{"url": "https://example.com/a.png"}'
    assert BaseNode._normalize_image_inputs(image_value) == [image_value]


def test_contact_file_into_prompt_supports_url_string_variable(monkeypatch):
    node = object.__new__(DummyNode)
    node.get_other_node_variable = lambda key: 'https://example.com/a.png'

    monkeypatch.setattr(DummyNode, 'get_file_base64_data',
                        classmethod(lambda cls, file_path: ('ZmFrZQ==', 'image/png')))

    human_message = HumanMessage(content=[{'type': 'text', 'text': 'describe it'}])
    result = node.contact_file_into_prompt(human_message, ['input.user_input'])

    assert result.content == [
        {'type': 'text', 'text': 'describe it'},
        {
            'type': 'image',
            'source_type': 'base64',
            'mime_type': 'image/png',
            'data': 'ZmFrZQ==',
        },
    ]


def test_contact_file_into_prompt_supports_runtime_batch_variable(monkeypatch):
    node = object.__new__(DummyNode)
    node.other_node_variable = {}
    node.get_other_node_variable = lambda key: None

    monkeypatch.setattr(DummyNode, 'get_file_base64_data',
                        classmethod(lambda cls, file_path: ('ZmFrZQ==', 'image/png')))

    human_message = HumanMessage(content=[{'type': 'text', 'text': 'describe it'}])
    result = node.contact_file_into_prompt(
        human_message,
        ['llm.batch_variable'],
        rich_url_inputs=True,
        variable_value_map={'llm.batch_variable': 'https://example.com/a.png'},
    )

    assert result.content[1]['data'] == 'ZmFrZQ=='
    assert node.other_node_variable['llm.batch_variable'] == 'https://example.com/a.png'
