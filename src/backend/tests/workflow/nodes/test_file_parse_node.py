import sys
import types
from unittest.mock import MagicMock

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


def create_file_parse_node(file_url="input_node.file_path"):
    node_data = BaseNodeData(
        id="file_parse_node",
        type="file_parse",
        name="file parse",
        group_params=[
            NodeGroupParams(
                params=[
                    NodeParams(key="file_url", value=file_url),
                    NodeParams(key="file_content_size", value=1000),
                    NodeParams(key="file_content", value=""),
                    NodeParams(key="file_metadata", value=""),
                    NodeParams(key="file_path", value=""),
                    NodeParams(key="image_file", value=""),
                ]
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
