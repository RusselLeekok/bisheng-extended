import datetime
from unittest.mock import MagicMock
from bisheng.workflow.common.node import BaseNodeData, NodeGroupParams, NodeParams
from bisheng.workflow.nodes.start.start import StartNode

def test_start_node_current_time_includes_weekday():
    # 构造基本的节点数据
    node_data = BaseNodeData(
        id="start_node",
        type="start",
        name="start",
        v=2,
        tab={"value": "start"},
        group_params=[
            NodeGroupParams(
                params=[
                    NodeParams(key="guide_word", value=""),
                    NodeParams(key="guide_question", value=""),
                    NodeParams(key="preset_question", value=[]),
                    NodeParams(key="custom_variables", value=[]),
                    NodeParams(key="chat_history", value=10),
                ]
            )
        ],
    )
    graph_state = MagicMock()
    graph_state.coerce_variable_value.side_effect = lambda _, value: value

    node = StartNode(
        node_data=node_data,
        workflow_id="workflow_id",
        user_id=1,
        graph_state=graph_state,
        target_edges=[],
        max_steps=10,
        callback=MagicMock(),
        workflow_name="workflow",
    )

    current_time = node.node_params.get('current_time')
    assert current_time is not None
    
    # 验证时间格式，形如 "2026-06-08 星期一 10:50:36"
    import re
    pattern = r'^\d{4}-\d{2}-\d{2} 星期[一二三四五六日] \d{2}:\d{2}:\d{2}$'
    assert re.match(pattern, current_time), f"current_time '{current_time}' does not match expected format 'YYYY-MM-DD 星期X HH:MM:SS'"
