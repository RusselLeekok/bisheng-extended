import json
import sys
import types
from unittest.mock import MagicMock, patch

from bisheng.workflow.common.node import BaseNodeData, NodeGroupParams, NodeParams

knowledge_service_module = types.ModuleType("bisheng.api.services.knowledge")
knowledge_service_module.KnowledgeService = MagicMock()
sys.modules.setdefault("bisheng.api.services.knowledge", knowledge_service_module)

knowledge_imp_module = types.ModuleType("bisheng.api.services.knowledge_imp")
knowledge_imp_module.read_chunk_text = MagicMock()
sys.modules.setdefault("bisheng.api.services.knowledge_imp", knowledge_imp_module)

schemas_module = types.ModuleType("bisheng.api.v1.schemas")
schemas_module.FileProcessBase = MagicMock()
sys.modules.setdefault("bisheng.api.v1.schemas", schemas_module)

knowledge_rag_module = types.ModuleType("bisheng.knowledge.domain.knowledge_rag")
knowledge_rag_module.KnowledgeRag = MagicMock()
sys.modules.setdefault("bisheng.knowledge.domain.knowledge_rag", knowledge_rag_module)

from bisheng.workflow.nodes.file_parse.file_parse import FileParseNode
from bisheng.workflow.nodes.input.input import ParseModeEnum


def create_file_parse_node(file_url="input_node.file_path", parse_config=None):
    params = [
        NodeParams(key="file_url", value=file_url),
        NodeParams(key="file_content_size", value=1000),
        NodeParams(key="file_content", value=""),
        NodeParams(key="file_metadata", value=""),
        NodeParams(key="file_path", value=""),
        NodeParams(key="image_file", value=""),
    ]
    if parse_config is not None:
        params.append(NodeParams(key="parse_config", value=parse_config))

    node_data = BaseNodeData(
        id="file_parse_node",
        type="file_parse",
        name="file parse",
        group_params=[
            NodeGroupParams(
                params=params
            )
        ],
    )
    graph_state = MagicMock()
    graph_state.get_variable_by_str.return_value = ["http://example.com/a.pdf"]
    return FileParseNode(
        node_data=node_data,
        workflow_id="workflow_id",
        user_id=1,
        graph_state=graph_state,
        target_edges=[],
        max_steps=10,
        callback=MagicMock(),
        workflow_name="workflow",
    )


def test_file_parse_node_calls_parse_upload_file_with_resolved_file_url():
    node = create_file_parse_node()
    node.parse_upload_file = MagicMock(return_value={
        "file_metadata": [{"document_name": "a.pdf"}],
        "file_content": "parsed content",
        "file_path": ["http://example.com/a.pdf"],
        "image_file": [],
    })

    result = node._run("exec_id")

    assert result["file_content"] == "parsed content"
    node.graph_state.get_variable_by_str.assert_called_once_with("input_node.file_path")
    node.parse_upload_file.assert_called_once()
    call_key, call_key_info, call_value = node.parse_upload_file.call_args.args
    assert call_key == "file_url"
    assert call_value == ["http://example.com/a.pdf"]
    assert call_key_info["file_parse_mode"] == ParseModeEnum.EXTRACT_TEXT
    assert call_key_info["file_content"] == "file_content"


def test_file_parse_node_extracts_url_from_label_prefixed_text():
    node = create_file_parse_node(file_url="file_url:https://example.com/a.docx")
    node.parse_upload_file = MagicMock(return_value={
        "file_metadata": [],
        "file_content": "",
        "file_path": ["https://example.com/a.docx"],
        "image_file": [],
    })

    node._run("exec_id")

    _, _, call_value = node.parse_upload_file.call_args.args
    assert call_value == ["https://example.com/a.docx"]


def test_file_parse_node_default_parse_config_enables_single_retry():
    node = create_file_parse_node()

    assert node._get_parse_config() == {
        "timeout": 60,
        "retry_on_failure": True,
        "max_retries": 1,
        "retry_interval": 1000,
        "error_handling": "none",
    }


def test_file_parse_node_builds_mineru_request_kwargs_from_parse_config():
    node = create_file_parse_node(parse_config={
        "return_content_list": False,
        "return_format": "parsed",
    })

    assert node._get_mineru_request_kwargs() == {
        "return_content_list": False,
        "return_format": "parsed",
    }


def test_file_parse_node_ignores_node_parse_method_and_keeps_global_mineru_config():
    node = create_file_parse_node(parse_config={
        "parse_method": "ocr",
        "return_content_list": "global",
    })

    assert node._get_mineru_request_kwargs() == {}


@patch("bisheng.workflow.nodes.input.input.KnowledgeService.get_upload_file_original_name")
@patch("bisheng.workflow.nodes.input.input.file_download")
def test_file_parse_node_keeps_raw_json_file_content_without_text_wrapper(mock_file_download, mock_original_name):
    node = create_file_parse_node(parse_config={"return_format": "content_list"})
    mock_file_download.return_value = ("local.pdf", "demo.pdf")
    mock_original_name.return_value = "demo.pdf"
    node.get_upload_file_path_content = MagicMock(return_value=([
        json.dumps([{"type": "text", "text": "hello"}], ensure_ascii=False)
    ], []))

    result = node.parse_upload_file('file_url', {
        'key': 'file_metadata',
        'file_content': 'file_content',
        'file_path': 'file_path',
        'image_file': 'image_file',
        'file_parse_mode': ParseModeEnum.EXTRACT_TEXT,
        'file_content_size': 15000,
        'mineru_request_kwargs': {'return_format': 'content_list'},
        'raw_json_file_content': True,
    }, ["http://example.com/demo.pdf"])

    assert json.loads(result["file_content"]) == [{"type": "text", "text": "hello"}]
    assert "[file name]" not in result["file_content"]


@patch("bisheng.workflow.nodes.input.input.KnowledgeService.get_upload_file_original_name")
@patch("bisheng.workflow.nodes.input.input.file_download")
def test_file_parse_node_returns_extracted_markdown_image_paths(mock_file_download, mock_original_name):
    node = create_file_parse_node()
    mock_file_download.return_value = ("local.pdf", "demo.pdf")
    mock_original_name.return_value = "demo.pdf"
    node.get_upload_file_path_content = MagicMock(return_value=([
        "text\n![image](/bisheng/tmp/images/doc-id/fig.png)"
    ], []))

    result = node.parse_upload_file('file_url', {
        'key': 'file_metadata',
        'file_content': 'file_content',
        'file_path': 'file_path',
        'image_file': 'image_file',
        'file_parse_mode': ParseModeEnum.EXTRACT_TEXT,
        'file_content_size': 15000,
    }, ["http://example.com/demo.pdf"])

    assert result["image_file"] == ["/bisheng/tmp/images/doc-id/fig.png"]


@patch("bisheng.workflow.nodes.input.input.KnowledgeService.get_upload_file_original_name")
@patch("bisheng.workflow.nodes.input.input.file_download")
def test_file_parse_node_returns_extracted_raw_json_image_paths(mock_file_download, mock_original_name):
    node = create_file_parse_node(parse_config={"return_format": "content_list"})
    mock_file_download.return_value = ("local.pdf", "demo.pdf")
    mock_original_name.return_value = "demo.pdf"
    node.get_upload_file_path_content = MagicMock(return_value=([
        json.dumps([
            {"type": "image", "img_path": "/bisheng/tmp/images/doc-id/fig.png"},
            {"type": "text", "text": "hello"},
        ], ensure_ascii=False)
    ], []))

    result = node.parse_upload_file('file_url', {
        'key': 'file_metadata',
        'file_content': 'file_content',
        'file_path': 'file_path',
        'image_file': 'image_file',
        'file_parse_mode': ParseModeEnum.EXTRACT_TEXT,
        'file_content_size': 15000,
        'mineru_request_kwargs': {'return_format': 'content_list'},
        'raw_json_file_content': True,
    }, ["http://example.com/demo.pdf"])

    assert result["image_file"] == ["/bisheng/tmp/images/doc-id/fig.png"]


@patch("bisheng.workflow.nodes.file_parse.file_parse.time.sleep")
def test_file_parse_node_retries_once_then_success(mock_sleep):
    node = create_file_parse_node(parse_config={
        "timeout": 30,
        "retry_on_failure": True,
        "max_retries": 1,
        "retry_interval": 1000,
    })
    node.parse_upload_file = MagicMock(side_effect=[
        RuntimeError("temporary parse error"),
        {
            "file_metadata": [{"document_name": "a.pdf"}],
            "file_content": "parsed content",
            "file_path": ["http://example.com/a.pdf"],
            "image_file": [],
        },
    ])

    result = node._run("exec_id")

    assert result["file_content"] == "parsed content"
    assert node.parse_upload_file.call_count == 2
    mock_sleep.assert_called_once_with(1.0)


@patch("bisheng.workflow.nodes.file_parse.file_parse.time.sleep")
def test_file_parse_node_does_not_retry_when_disabled(mock_sleep):
    node = create_file_parse_node(parse_config={
        "retry_on_failure": False,
        "max_retries": 3,
    })
    node.parse_upload_file = MagicMock(side_effect=RuntimeError("parse error"))

    try:
        node._run("exec_id")
    except RuntimeError as exc:
        assert str(exc) == "parse error"
    else:
        raise AssertionError("expected parse error")

    assert node.parse_upload_file.call_count == 1
    mock_sleep.assert_not_called()


@patch("bisheng.workflow.nodes.file_parse.file_parse.time.sleep")
def test_file_parse_node_ignores_error_when_configured(mock_sleep):
    node = create_file_parse_node(parse_config={
        "retry_on_failure": False,
        "error_handling": "ignore",
    })
    node.parse_upload_file = MagicMock(side_effect=RuntimeError("parse error"))

    result = node._run("exec_id")

    assert result == {
        "file_metadata": [],
        "file_content": "",
        "file_path": [],
        "image_file": [],
    }
    assert node.parse_upload_file.call_count == 1
    mock_sleep.assert_not_called()
