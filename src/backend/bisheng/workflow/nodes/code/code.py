from typing import Any

from bisheng.workflow.nodes.base import BaseNode
from bisheng.workflow.nodes.code.code_parse import CodeParser


class WorkflowDict(dict):
    """Allow workflow dict inputs to be used with attribute access in code nodes."""

    def __getattr__(self, key: str) -> Any:
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc

    def __getitem__(self, key: Any) -> Any:
        if key == 0 and key not in self:
            return self
        return super().__getitem__(key)


def wrap_workflow_value(value: Any) -> Any:
    if isinstance(value, dict) and not isinstance(value, WorkflowDict):
        return WorkflowDict({key: wrap_workflow_value(val) for key, val in value.items()})
    if isinstance(value, list):
        return [wrap_workflow_value(one) for one in value]
    return value


class CodeNode(BaseNode):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._code_input = self.node_params['code_input']
        self._code = self.node_params['code']
        self._code_output = self.node_params['code_output']

        self._code_parser = CodeParser(self._code)
        self._last_code_input = {}

        self._register_code_output_types()
        self._parse_code()

    def handle_input(self, user_input: dict) -> Any:
        self.node_params.update(user_input)
        self._code_input = self.node_params['code_input']
        self._code_output = self.node_params['code_output']
        self._code = self.node_params['code']
        self._register_code_output_types()

    def _register_code_output_types(self):
        for one in self._code_output or []:
            if one.get('type') in ['int', 'float', 'bool']:
                self.graph_state.set_variable_type_by_str(f"{self.id}.{one['key']}", one['type'])

    def _parse_code(self):
        try:
            self._code_parser.parse_code()
        except Exception as e:
            raise Exception(f"CodeNode {self.name} exec code error: " + str(e))

    def _run(self, unique_id: str):
        main_params, writable_variables = self._parse_code_input()
        self._last_code_input = main_params

        main_ret, local_vars = self._code_parser.exec_method(
            'main', capture_locals=True, **main_params)
        main_ret = self._parse_code_output(main_ret)
        self._write_back_custom_variables(writable_variables, local_vars)

        return main_ret

    def parse_log(self, unique_id: str, result: dict):
        return [[
            {"key": "code_input", "value": self._last_code_input, "type": "params"},
            {"key": "code_output", "value": result, "type": "params"}
        ]]

    def _parse_code_input(self) -> tuple[dict, dict]:
        ret = {}
        writable_variables = {}
        for one in self._code_input:
            if one["type"] == "ref":
                ret[one['key']] = wrap_workflow_value(self.get_other_node_variable(one['value']))
                if '.custom_variables#' in one['value']:
                    writable_variables[one['key']] = one['value']
            else:
                ret[one['key']] = wrap_workflow_value(one['value'])
        return ret, writable_variables

    def _write_back_custom_variables(self, writable_variables: dict, local_vars: dict):
        for param_key, variable_key in writable_variables.items():
            if param_key not in local_vars:
                continue
            self.graph_state.set_variable_by_str(variable_key, local_vars[param_key])

    def _parse_code_output(self, result: dict) -> dict:
        if not self._code_output:
            return {}
        if not isinstance(result, dict):
            raise Exception(f"CodeNode {self.name} main function output must be dict")
        ret = {}
        for one in self._code_output:
            if one["key"] not in result:
                raise Exception(f"CodeNode {self.name} main function output must have key {one['key']}")
            value = result.get(one['key'])
            if one.get('type') in ['int', 'float', 'bool']:
                value = self.graph_state.coerce_variable_value(f"{self.id}.{one['key']}", value)
            ret[one['key']] = value
        return ret
