import json
from typing import Any, Dict, Optional, List

from langchain.memory import ConversationBufferWindowMemory
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    get_buffer_string,
    BaseMessage,
    messages_from_dict,
    messages_to_dict,
)
from pydantic import BaseModel, Field

from bisheng.llm.domain.system_prompt import (
    build_current_time_system_prompt,
    contains_current_time_prompt_text,
    messages_contain_current_time_prompt,
)


class GraphState(BaseModel):
    """ All nodes Global State Management """

    # Store Chat History
    history_memory: Optional[ConversationBufferWindowMemory] = None

    # Global Variable Pool
    variables_pool: Dict[str, Dict[str, Any]] = Field(default_factory=dict, description='Global Variable Pool: {node_id: {key: value}}')

    # Global Variable Type Pool
    variable_type_pool: Dict[str, str] = Field(default_factory=dict, description='Global Variable Type Pool: {node_id.key#index: type}')

    # Current-time prompt should be injected only once per conversation history.
    current_time_prompt_consumed: bool = False

    def dump_runtime_state(self) -> Dict[str, Any]:
        """Dump picklable graph state for workflow resume."""
        history_state = None
        if self.history_memory:
            history_state = {
                'k': self.history_memory.k,
                'human_prefix': self.history_memory.human_prefix,
                'ai_prefix': self.history_memory.ai_prefix,
                'messages': messages_to_dict(self.history_memory.chat_memory.messages),
            }
        return {
            'variables_pool': self.variables_pool,
            'variable_type_pool': self.variable_type_pool,
            'history_memory': history_state,
            'current_time_prompt_consumed': self.current_time_prompt_consumed,
        }

    def restore_runtime_state(self, state: Dict[str, Any]):
        """Restore graph state dumped by dump_runtime_state."""
        self.variables_pool = state.get('variables_pool') or {}
        self.variable_type_pool = state.get('variable_type_pool') or {}
        self.current_time_prompt_consumed = state.get('current_time_prompt_consumed', False)
        history_state = state.get('history_memory')
        if not history_state:
            return
        self.history_memory = ConversationBufferWindowMemory(
            k=history_state.get('k', 10),
            human_prefix=history_state.get('human_prefix', 'Human'),
            ai_prefix=history_state.get('ai_prefix', 'AI'),
        )
        self.history_memory.chat_memory.add_messages(
            messages_from_dict(history_state.get('messages') or []))

    def get_history_memory(self, count: int) -> str:
        """ Get chat history
        'Cause it's not.1Right.1, so rewrite buffer_as_str"""
        if not count:
            count = self.history_memory.k
        if count == 0:
            return ''
        messages = self.history_memory.chat_memory.messages[-count:]
        return get_buffer_string(
            messages,
            human_prefix=self.history_memory.human_prefix,
            ai_prefix=self.history_memory.ai_prefix,
        )

    def get_history_list(self, count: int) -> List[BaseMessage]:
        return self.history_memory.buffer_as_messages[-count:]

    def consume_current_time_prompt(self) -> str:
        history_messages = self.history_memory.buffer_as_messages if self.history_memory else []
        if self.current_time_prompt_consumed or messages_contain_current_time_prompt(history_messages):
            self.current_time_prompt_consumed = True
            return ''
        self.current_time_prompt_consumed = True
        current_time_prompt = build_current_time_system_prompt()
        self._append_current_time_to_latest_human_message(current_time_prompt)
        return current_time_prompt

    def _append_current_time_to_latest_human_message(self, current_time_prompt: str) -> None:
        if not self.history_memory:
            return
        messages = self.history_memory.chat_memory.messages
        for index in range(len(messages) - 1, -1, -1):
            if isinstance(messages[index], HumanMessage):
                content = messages[index].content or ''
                if contains_current_time_prompt_text(content):
                    return
                messages[index].content = f"{current_time_prompt}\n\n{content}" if content else current_time_prompt
                return
        self.history_memory.chat_memory.add_messages([HumanMessage(content=current_time_prompt)])

    def save_context(self, content: str, msg_sender: str) -> None:
        """  Save chat
        workflow In special cases, the process will have multiple rounds of interaction, so it is not one-to-one, reworking the message structure"""
        if msg_sender == 'human':
            self.history_memory.chat_memory.add_messages([HumanMessage(content=content)])
        elif msg_sender == 'AI':
            self.history_memory.chat_memory.add_messages([AIMessage(content=content)])

    def set_variable(self, node_id: str, key: str, value: Any):
        """ Put the data generated by the node into a global variable """
        if node_id not in self.variables_pool:
            self.variables_pool[node_id] = {}
        self.variables_pool[node_id][key] = value

    def set_variable_type_by_str(self, contact_key: str, value_type: str):
        self.variable_type_pool[contact_key] = value_type or 'string'

    @staticmethod
    def normalize_json_text(value: Any) -> str:
        value = str(value)
        unicode_spaces = {
            '\u00a0', '\u1680', '\u2000', '\u2001', '\u2002', '\u2003', '\u2004',
            '\u2005', '\u2006', '\u2007', '\u2008', '\u2009', '\u200a', '\u202f',
            '\u205f', '\u3000', '\ufeff',
        }
        zero_width_chars = {'\u200b', '\u200c', '\u200d'}
        return ''.join(
            '' if char in zero_width_chars else ' ' if char in unicode_spaces else char
            for char in value
        )

    @classmethod
    def parse_json_object(cls, value: Any) -> dict:
        try:
            parsed_value = json.loads(value)
        except (TypeError, json.JSONDecodeError):
            parsed_value = json.loads(cls.normalize_json_text(value))
        if not isinstance(parsed_value, dict):
            raise ValueError('value must be a json object')
        return parsed_value

    @classmethod
    def parse_json_list(cls, value: Any) -> list:
        try:
            parsed_value = json.loads(value)
        except (TypeError, json.JSONDecodeError):
            parsed_value = json.loads(cls.normalize_json_text(value))
        if not isinstance(parsed_value, list):
            raise ValueError('value must be a json list')
        return parsed_value

    def coerce_variable_value(self, contact_key: str, value: Any) -> Any:
        value_type = self.variable_type_pool.get(contact_key)
        if not value_type:
            return value
        if value in [None, '']:
            return value
        if value_type == 'int':
            return int(value)
        if value_type == 'float':
            return float(value)
        if value_type == 'bool':
            if isinstance(value, bool):
                return value
            if isinstance(value, (int, float)):
                return bool(value)
            value = str(value).strip().lower()
            if value in ['true', '1']:
                return True
            if value in ['false', '0']:
                return False
            raise ValueError(f'variable {contact_key} value {value} cannot convert to bool')
        if value_type == 'object':
            if isinstance(value, dict):
                return value
            try:
                value = self.parse_json_object(value)
            except ValueError:
                raise ValueError(f'variable {contact_key} value must be a json object')
            return value
        if value_type == 'list':
            if isinstance(value, list):
                return value
            try:
                value = self.parse_json_list(value)
            except ValueError:
                raise ValueError(f'variable {contact_key} value must be a json list')
            return value
        return str(value) if value is not None else ''

    def get_variable(self, node_id: str, key: str, count: Optional[int] = None) -> Any:
        """ Get data from global variables """
        if node_id not in self.variables_pool:
            return None

        if key == 'chat_history':
            return self.get_history_memory(count=count)
        return self.variables_pool[node_id].get(key)

    def get_variable_by_str(self, contact_key: str, history_count: Optional[int] = None) -> Any:
        """
        Get data from global variables
        contact_key: node_id.key#index  #indexNot necessarily
        """
        tmp_list = contact_key.split('.', 1)
        node_id = tmp_list[0]
        var_key = tmp_list[1]
        variable_val_index = None
        if var_key.find('#') != -1:
            var_key, variable_val_index = var_key.split('#')
        variable_val = self.get_variable(node_id, var_key, history_count)

        # Handling of array variables
        if variable_val_index:
            if isinstance(variable_val, list):
                variable_val_index = int(variable_val_index)
                if len(variable_val) <= variable_val_index:
                    raise Exception(f'variable {contact_key} index out of range')
                return variable_val[variable_val_index]
            elif isinstance(variable_val, dict):
                return variable_val.get(variable_val_index)
            else:
                raise Exception(f'variable {contact_key} is not a list or dict, not support #index')

        return variable_val

    def set_variable_by_str(self, contact_key: str, value: Any):
        tmp_list = contact_key.split('.', 1)
        node_id = tmp_list[0]
        var_key = tmp_list[1]
        value = self.coerce_variable_value(contact_key, value)
        if var_key.find('#') != -1:
            var_key, variable_val_index = var_key.split('#')
            old_value = self.get_variable(node_id, var_key)
            if not old_value:
                old_value = {}
            old_value[variable_val_index] = value
            value = old_value
        self.set_variable(node_id, var_key, value)

    def get_all_variables(self) -> Dict[str, Any]:
        """ Get all variables,keyarenode_id.keyformat;  """
        ret = {}
        for node_id, node_variables in self.variables_pool.items():
            for key, value in node_variables.items():
                ret[f'{node_id}.{key}'] = self.get_variable(node_id, key)
                # get preset_question and custom_variables all keys
                if key in ['preset_question', 'custom_variables']:
                    for k, v in value.items():
                        ret[f'{node_id}.{key}#{k}'] = v
        return ret
