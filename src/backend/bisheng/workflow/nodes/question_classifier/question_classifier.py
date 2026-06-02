import json
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from loguru import logger

from bisheng.common.constants.enums.telemetry import ApplicationTypeEnum
from bisheng.llm.domain.services import LLMService
from bisheng.workflow.callback.llm_callback import LLMNodeCallbackHandler
from bisheng.workflow.nodes.base import BaseNode


class QuestionClassifierNode(BaseNode):
    SYSTEM_PROMPT = """You are a question classifier.
Classify the user input into exactly one of the provided classes.
Return only valid JSON in this format: {"class_id": "<one class id>"}.
Do not include markdown, explanations, confidence, or any text outside the JSON."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._next_node_id = None
        self._input_text = None
        self._classes = self.node_params.get('classes') or []
        self._class_map = {one.get('id'): one for one in self._classes if one.get('id')}
        self._raw_output = ''
        self._selected_class = None
        self._fallback_reason = ''
        self._reasoning_content = ''
        self._llm = None
        self._init_llm()

    def _init_llm(self):
        model_id = self.node_params.get('model_id')
        if not model_id:
            return
        self._llm = LLMService.get_bisheng_llm_sync(model_id=model_id,
                                                    temperature=self.node_params.get('temperature', 0),
                                                    app_id=self.workflow_id,
                                                    app_name=self.workflow_name,
                                                    app_type=ApplicationTypeEnum.WORKFLOW,
                                                    user_id=self.user_id)

    def _validate_config(self):
        if not self.node_params.get('input_text'):
            raise ValueError(f'QuestionClassifierNode {self.name} input_text is empty')
        if not self.node_params.get('model_id'):
            raise ValueError(f'QuestionClassifierNode {self.name} model_id is empty')
        if not self._classes:
            raise ValueError(f'QuestionClassifierNode {self.name} classes is empty')
        if not self._class_map:
            raise ValueError(f'QuestionClassifierNode {self.name} valid classes is empty')
        if self._llm is None:
            self._init_llm()
        if self._llm is None:
            raise ValueError(f'QuestionClassifierNode {self.name} llm is not initialized')

    def _run(self, unique_id: str):
        self._validate_config()
        self._input_text = self.get_other_node_variable(self.node_params['input_text'])
        if self._input_text is None or self._input_text == '':
            raise ValueError(f'QuestionClassifierNode {self.name} input variable value is empty')

        self._raw_output = ''
        self._selected_class = None
        self._fallback_reason = ''
        self._reasoning_content = ''

        try:
            self._raw_output, self._reasoning_content = self._invoke_llm(unique_id)
            class_id = self._parse_class_id(self._raw_output)
            self._selected_class = self._class_map.get(class_id)
            if not self._selected_class:
                self._fallback_reason = f'class id {class_id!r} not found'
        except Exception as exc:
            logger.warning(f'QuestionClassifierNode {self.id} fallback to else: {exc}')
            self._fallback_reason = str(exc)

        if self._selected_class:
            self._next_node_id = self.get_next_node_id(self._selected_class['id'])
            logger.info(f'QuestionClassifierNode {self.id} route class {self._selected_class["id"]}: {self._next_node_id}')
            return {
                'class_name': self._selected_class.get('description') or self._selected_class.get('label') or '',
                'class_label': self._selected_class.get('label') or '',
            }

        self._next_node_id = self.get_next_node_id('right_handle')
        return {
            'class_name': 'Other',
            'class_label': 'Other',
        }

    def _invoke_llm(self, unique_id: str) -> tuple[str, str]:
        class_lines = []
        for one in self._classes:
            desc = one.get("description", "")
            if desc:
                desc, _ = self.parse_msg_with_variables(desc)
            class_lines.append(
                f'- id: {one.get("id")}\n  label: {one.get("label", "")}\n  description: {desc}'
            )

        instruction = self.node_params.get('instruction') or ''
        if instruction:
            instruction, _ = self.parse_msg_with_variables(instruction)
        user_prompt = (
            f'Classes:\n{chr(10).join(class_lines)}\n\n'
            f'Additional instruction:\n{instruction}\n\n'
            f'User input:\n{self._input_text}'
        )
        llm_callback = LLMNodeCallbackHandler(callback=self.callback_manager,
                                              unique_id=unique_id,
                                              node_id=self.id,
                                              node_name=self.name,
                                              output=False,
                                              output_key='class_label',
                                              cancel_llm_end=True)
        result = self._llm.invoke([
            SystemMessage(content=self.SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ], config=RunnableConfig(callbacks=[llm_callback]))
        return self._message_content_to_text(result.content), llm_callback.reasoning_content

    @classmethod
    def _parse_class_id(cls, content: str) -> str | None:
        content = cls._extract_json_text(content)
        parsed = json.loads(content)
        if isinstance(parsed, dict):
            class_id = parsed.get('class_id') or parsed.get('id')
            return str(class_id) if class_id is not None else None
        return None

    @staticmethod
    def _extract_json_text(content: str) -> str:
        content = (content or '').strip()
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

    def parse_log(self, unique_id: str, result: dict) -> Any:
        log_data = [
            {"key": "input_text", "value": self._input_text, "type": "params"},
            {"key": "classes", "value": self._classes, "type": "params"},
            {"key": "raw_output", "value": self._raw_output, "type": "params"},
            {"key": f'{self.id}.class_name', "value": result.get('class_name'), "type": "variable"},
            {"key": f'{self.id}.class_label', "value": result.get('class_label'), "type": "variable"},
        ]
        if self._reasoning_content:
            log_data.insert(2, {"key": "Thinking about content", "value": self._reasoning_content, "type": "params"})
        if self._fallback_reason:
            log_data.append({"key": "fallback_reason", "value": self._fallback_reason, "type": "params"})
        return [log_data]

    def is_condition_node(self) -> bool:
        return True

    def route_node(self, state: dict) -> str:
        return self._next_node_id
