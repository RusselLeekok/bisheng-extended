from typing import Any, Dict

from bisheng.workflow.nodes.base import BaseNode


class VariableAssignNode(BaseNode):
    """Assign values to existing workflow variables."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._assignments = self.node_params.get('assignments') or []
        self._assignment_log = []

    def handle_input(self, user_input: dict) -> Any:
        super().handle_input(user_input)
        self._assignments = self.node_params.get('assignments') or []

    def _resolve_right_value(self, assignment: dict) -> Any:
        if assignment.get('right_value_type') == 'ref':
            right_var = assignment.get('right_value')
            if not right_var:
                raise ValueError(f'VariableAssignNode {self.name} right variable is empty')
            return self.get_other_node_variable(right_var)
        return assignment.get('right_value')

    def _run(self, unique_id: str) -> Dict[str, Any]:
        self._assignment_log = []
        for assignment in self._assignments:
            left_var = assignment.get('left_var')
            if not left_var:
                raise ValueError(f'VariableAssignNode {self.name} left variable is empty')
            value = self._resolve_right_value(assignment)
            self.graph_state.set_variable_by_str(left_var, value)
            self._assignment_log.append({
                'left_var': left_var,
                'left_label': assignment.get('left_label') or left_var,
                'right_value_type': assignment.get('right_value_type'),
                'right_value': assignment.get('right_label') or assignment.get('right_value'),
                'value': value,
            })
        return {}

    def parse_log(self, unique_id: str, result: dict) -> Any:
        return [[
            {
                "key": one['left_label'],
                "value": one['value'],
                "type": "variable",
            } for one in self._assignment_log
        ]]
