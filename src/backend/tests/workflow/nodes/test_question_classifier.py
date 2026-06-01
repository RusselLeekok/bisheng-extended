from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from bisheng.workflow.common.node import BaseNodeData
from bisheng.workflow.nodes.question_classifier.question_classifier import QuestionClassifierNode


def create_node(llm_output='{"class_id": "after_sale"}', input_value='我的订单需要退款'):
    fake_llm = MagicMock()
    fake_llm.invoke.return_value = SimpleNamespace(content=llm_output)
    graph_state = MagicMock()
    graph_state.get_variable_by_str.return_value = input_value

    node_data = BaseNodeData(
        id='question_classifier_test',
        type='question_classifier',
        name='问题分类器',
        group_params=[],
    )
    target_edges = [
        SimpleNamespace(sourceHandle='after_sale', target='after_sale_node'),
        SimpleNamespace(sourceHandle='usage', target='usage_node'),
        SimpleNamespace(sourceHandle='right_handle', target='other_node'),
    ]
    with patch('bisheng.workflow.nodes.question_classifier.question_classifier.LLMService.get_bisheng_llm_sync',
               return_value=fake_llm):
        node = QuestionClassifierNode(
            node_data=node_data,
            workflow_id='workflow_1',
            user_id=1,
            graph_state=graph_state,
            target_edges=target_edges,
            max_steps=10,
            callback=MagicMock(),
            workflow_name='测试工作流',
        )
    node.node_params = {
        'input_text': 'input.user_input',
        'model_id': 'model_1',
        'temperature': 0,
        'instruction': '',
        'classes': [
            {'id': 'after_sale', 'label': '售后', 'description': '退款、退货、订单售后问题'},
            {'id': 'usage', 'label': '产品使用', 'description': '产品功能、操作方法问题'},
        ],
    }
    node._classes = node.node_params['classes']
    node._class_map = {one['id']: one for one in node._classes}
    node._llm = fake_llm
    return node


def test_question_classifier_routes_to_matched_class():
    node = create_node()

    result = node._run('exec_1')

    assert result == {
        'class_name': '退款、退货、订单售后问题',
        'class_label': '售后',
    }
    assert node.route_node({}) == ['after_sale_node']


@pytest.mark.parametrize('llm_output', [
    '{"class_id": "unknown"}',
    'not json',
    '{}',
])
def test_question_classifier_fallback_to_else(llm_output):
    node = create_node(llm_output=llm_output)

    result = node._run('exec_1')

    assert result == {
        'class_name': 'Other',
        'class_label': 'Other',
    }
    assert node.route_node({}) == ['other_node']


def test_question_classifier_fallback_when_llm_raises():
    node = create_node()
    node._llm.invoke.side_effect = RuntimeError('llm unavailable')

    result = node._run('exec_1')

    assert result['class_label'] == 'Other'
    assert node.route_node({}) == ['other_node']


def test_question_classifier_empty_input_raises():
    node = create_node(input_value='')

    with pytest.raises(ValueError, match='input variable value is empty'):
        node._run('exec_1')


def test_question_classifier_empty_classes_raises():
    node = create_node()
    node.node_params['classes'] = []
    node._classes = []
    node._class_map = {}

    with pytest.raises(ValueError, match='classes is empty'):
        node._run('exec_1')
