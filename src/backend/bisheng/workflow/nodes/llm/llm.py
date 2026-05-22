import json
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from loguru import logger

from bisheng.common.constants.enums.telemetry import ApplicationTypeEnum
from bisheng.llm.domain.system_prompt import append_current_time_to_prompt
from bisheng.llm.domain.services import LLMService
from bisheng.workflow.callback.llm_callback import LLMNodeCallbackHandler
from bisheng.workflow.nodes.base import BaseNode
from bisheng.workflow.nodes.prompt_template import PromptTemplateParser


class LLMNode(BaseNode):
    JSON_OUTPUT_PROMPT = (
        'You must output only valid JSON. Prefer a JSON array as the top-level value. '
        'Do not include markdown, explanations, or any text outside the JSON.'
    )
    STRUCTURED_OUTPUT_FORMATS = {'json', 'list'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Determine if it is a single or batch
        self._tab = self.node_data.tab['value']

        # Whether to output the results to the user
        self._output_user = self.node_params.get('output_user', False)

        self._output_format = self.node_params.get('output_format') or self.node_params.get('out_format', 'text')

        self._image_prompt = self.node_params.get('image_prompt', [])

        # Inisialisasiprompt
        self._system_prompt = PromptTemplateParser(template=self.node_params['system_prompt'])
        self._system_variables = self._system_prompt.extract()
        self._user_prompt = PromptTemplateParser(template=self.node_params['user_prompt'])
        self._user_variables = self._user_prompt.extract()

        # Data required to store logs
        self._system_prompt_list = []
        self._user_prompt_list = []
        self._batch_variable_list = []
        self._log_reasoning_content = []
        self._raw_output_list = []
        self._output_key_list = []
        self._parsed_output_list = []

        # InisialisasillmObjects
        self._llm = LLMService.get_bisheng_llm_sync(model_id=self.node_params['model_id'],
                                                    temperature=self.node_params.get('temperature', 0.3),
                                                    app_id=self.workflow_id,
                                                    app_name=self.workflow_name,
                                                    app_type=ApplicationTypeEnum.WORKFLOW,
                                                    user_id=self.user_id)

    def _run(self, unique_id: str):
        self._system_prompt_list = []
        self._user_prompt_list = []
        self._batch_variable_list = []
        self._log_reasoning_content = []
        self._raw_output_list = []
        self._output_key_list = []
        self._parsed_output_list = []

        result = {}
        if self._tab == 'single':
            result['output'], reasoning_content, raw_output = self._run_once(None, unique_id, 'output')
            self._output_key_list.append('output')
            self._parsed_output_list.append(result['output'])
            self._log_reasoning_content.append(reasoning_content)
            self._raw_output_list.append(raw_output)
        else:
            for index, one in enumerate(self.node_params['batch_variable']):
                output_key = self.node_params['output'][index]['key']
                batch_outputs = []
                batch_items = self._parse_batch_variable_items(self.get_other_node_variable(one))
                for batch_item in batch_items:
                    self._batch_variable_list.append(batch_item)
                    output, reasoning_content, raw_output = self._run_once(one, unique_id, output_key, batch_item)
                    batch_outputs.append(output)
                    self._output_key_list.append(output_key)
                    self._parsed_output_list.append(output)
                    self._log_reasoning_content.append(reasoning_content)
                    self._raw_output_list.append(raw_output)
                result[output_key] = batch_outputs[0] if len(batch_outputs) == 1 else batch_outputs

        if self._output_user:
            for raw_output in self._raw_output_list:
                self.graph_state.save_context(content=raw_output, msg_sender='AI')
        return result

    def parse_log(self, unique_id: str, result: dict) -> Any:
        ret = []
        for index, output_key in enumerate(self._output_key_list):
            one_ret = [
                {"key": "system_prompt", "value": self._system_prompt_list[index], "type": "params"},
                {"key": "user_prompt", "value": self._user_prompt_list[index], "type": "params"},
            ]
            if self._log_reasoning_content[index]:
                one_ret.append({"key": "Thinking about content", "value": self._log_reasoning_content[index], "type": "params"})
            one_ret.append({"key": f'{self.id}.{output_key}', "value": self._parsed_output_list[index], "type": "variable"})
            if self._batch_variable_list:
                one_ret.insert(0, {"key": f"{self.id}.batch_variable", "value": self._batch_variable_list[index],
                                   "type": "variable"})
            ret.append(one_ret)
        return ret

    def _run_once(self,
                  input_variable: str = None,
                  unique_id: str = None,
                  output_key: str = None,
                  batch_variable: Any = None) -> (str, str):
        # Description is a variable that references a batch, The value of the variable needs to be replaced with the variable selected by the user
        special_variable = f'{self.id}.batch_variable'
        variable_map = {}
        for one in self._system_variables:
            if input_variable and one == special_variable:
                variable_map[one] = self._format_batch_variable(batch_variable)
                continue
            variable_map[one] = self.get_other_node_variable(one)
        system = self._system_prompt.format(variable_map)
        system = self._append_json_output_prompt(system)
        self._system_prompt_list.append(system)

        variable_map = {}
        for one in self._user_variables:
            if input_variable and one == special_variable:
                variable_map[one] = self._format_batch_variable(batch_variable)
                continue
            variable_map[one] = self.get_other_node_variable(one)
        user = self._user_prompt.format(variable_map)
        current_time_prompt = self.graph_state.consume_current_time_prompt()
        if current_time_prompt:
            user = append_current_time_to_prompt(user, current_time_prompt)
        self._user_prompt_list.append(user)

        logger.debug(
            f'outputkey={output_key} workflow llm node prompt: system: {system}\nuser: {user}')
        llm_callback = LLMNodeCallbackHandler(callback=self.callback_manager,
                                              unique_id=unique_id,
                                              node_id=self.id,
                                              node_name=self.name,
                                              output=self._output_user,
                                              output_key=output_key)
        config = RunnableConfig(callbacks=[llm_callback])
        inputs = []
        if system:
            inputs.append(SystemMessage(content=system))

        human_message = HumanMessage(content=[{
            'type': 'text',
            'text': user
        }])
        image_variable_value_map = {special_variable: batch_variable} if input_variable else None
        human_message = self.contact_file_into_prompt(
            human_message,
            self._image_prompt,
            rich_url_inputs=self._tab == 'batch',
            variable_value_map=image_variable_value_map,
        )
        inputs.append(human_message)

        logger.debug(f'llm invoke chat_history: {inputs} {self._image_prompt}')

        result = self._llm.invoke(inputs, config=config)

        raw_output = self._message_content_to_text(result.content)
        return self._parse_output(raw_output), llm_callback.reasoning_content, raw_output

    def _append_json_output_prompt(self, system: str) -> str:
        if self._output_format not in self.STRUCTURED_OUTPUT_FORMATS:
            return system
        if system:
            return f'{system}\n\n{self.JSON_OUTPUT_PROMPT}'
        return self.JSON_OUTPUT_PROMPT

    def _parse_output(self, content: str) -> Any:
        if self._output_format not in self.STRUCTURED_OUTPUT_FORMATS:
            return content
        return self.parse_json_output(content)

    @classmethod
    def _parse_batch_variable_items(cls, value: Any) -> list:
        if value is None:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return []
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                return [value]
            if isinstance(parsed, list):
                return parsed
            if isinstance(parsed, dict):
                return [parsed]
            return [parsed]
        return [value]

    @staticmethod
    def _format_batch_variable(value: Any) -> Any:
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        return value

    @classmethod
    def parse_json_output(cls, content: str) -> list:
        json_text = cls._extract_json_text(content)
        if not json_text:
            return []
        try:
            parsed = json.loads(json_text)
        except json.JSONDecodeError as exc:
            logger.warning(f'LLM structured output is not valid JSON, fallback to raw text list: {exc.msg}')
            return [json_text]
        if isinstance(parsed, list):
            return parsed
        return [parsed]

    @staticmethod
    def _extract_json_text(content: str) -> str:
        content = content.strip()
        fenced_match = re.fullmatch(r'```(?:json)?[ \t]*\r?\n?(.*?)\r?\n?```', content,
                                    flags=re.IGNORECASE | re.DOTALL)
        if fenced_match:
            return fenced_match.group(1).strip()
        return content

    @staticmethod
    def _message_content_to_text(content: Any) -> str:
        if isinstance(content, list):
            return ''.join([one.get('text', '') for one in content if isinstance(one, dict)])
        return content or ''
