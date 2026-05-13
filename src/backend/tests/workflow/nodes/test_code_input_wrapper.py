from bisheng.workflow.nodes.code.code import wrap_workflow_value


def test_wrap_workflow_dict_supports_attribute_access():
    value = wrap_workflow_value({'impactAssessment': 'ok'})

    assert value.impactAssessment == 'ok'
    assert value['impactAssessment'] == 'ok'


def test_wrap_workflow_dict_supports_zero_index_compatibility():
    value = wrap_workflow_value({'impactAssessment': 'ok'})

    assert value[0]['impactAssessment'] == 'ok'


def test_wrap_workflow_list_keeps_list_access_and_wraps_items():
    value = wrap_workflow_value([{'impactAssessment': 'ok'}])

    assert value[0].impactAssessment == 'ok'
    assert value[0]['impactAssessment'] == 'ok'
