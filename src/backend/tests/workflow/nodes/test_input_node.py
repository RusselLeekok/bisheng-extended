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

from bisheng.workflow.nodes.input.input import InputNode


def create_form_input_node(form_items):
    node_data = BaseNodeData(
        id="input_node",
        type="input",
        name="input",
        v=2,
        tab={"value": "form_input"},
        group_params=[
            NodeGroupParams(
                params=[
                    NodeParams(
                        key="form_input",
                        value=form_items,
                    )
                ]
            )
        ],
    )
    graph_state = MagicMock()
    graph_state.coerce_variable_value.side_effect = lambda _, value: value
    return InputNode(
        node_data=node_data,
        workflow_id="workflow_id",
        user_id=1,
        graph_state=graph_state,
        target_edges=[],
        max_steps=10,
        callback=MagicMock(),
        workflow_name="workflow",
    )


def test_form_input_empty_display_value_uses_key_as_label():
    node = create_form_input_node([
        {
            "key": "document_content",
            "type": "text",
            "value": "",
            "default_value": "parsed content",
        }
    ])

    result = node._run("exec_id")

    assert result == {"document_content": "parsed content"}
    node.graph_state.save_context.assert_called_once_with(
        content="document_content: parsed content\n",
        msg_sender="human",
    )


def test_form_input_schema_keeps_file_value_list():
    node = create_form_input_node([
        {
            "key": "file_path",
            "type": "file",
            "value": ["/tmp/a.xlsx"],
            "file_content": "file_content",
            "file_path": "file_path",
            "image_file": "image_file",
        }
    ])

    schema = node.get_input_schema()

    assert schema.value[0]["value"] == ["/tmp/a.xlsx"]


def test_form_input_file_value_list_uses_key_as_label():
    node = create_form_input_node([
        {
            "key": "file_path",
            "type": "file",
            "value": ["/tmp/a.xlsx"],
            "file_content": "file_content",
            "file_path": "file_path",
            "image_file": "image_file",
        }
    ])
    node.parse_upload_file = MagicMock(return_value={
        "file_path": [{"document_name": "a.xlsx"}],
        "file_content": "",
        "image_file": [],
    })

    result = node._run("exec_id")

    assert result == {
        "file_path": [{"document_name": "a.xlsx"}],
        "file_content": "",
        "image_file": [],
    }
    node.parse_upload_file.assert_called_once()
    call_key, call_key_info, call_value = node.parse_upload_file.call_args.args
    assert call_key.startswith("file_")
    assert call_key_info["key"] == "file_path"
    assert call_key_info["value"] == ["/tmp/a.xlsx"]
    assert call_value == ["/tmp/a.xlsx"]
    node.graph_state.save_context.assert_called_once_with(
        content="file_path: a.xlsx\n",
        msg_sender="human",
    )
