from typing import Optional, Any

from langchain_core.language_models import LanguageModelInput
from langchain_openai import ChatOpenAI
from langchain_openai.chat_models import base as openai_chat_base
from loguru import logger


def _find_thinking_config(value: Any, path: str = '') -> tuple[Optional[bool], str]:
    if isinstance(value, dict):
        if value.get('enable_thinking') is not None:
            return bool(value.get('enable_thinking')), f'{path}.enable_thinking'.strip('.')
        thinking = value.get('thinking')
        if isinstance(thinking, dict) and thinking.get('type') is not None:
            return thinking.get('type') == 'enabled', f'{path}.thinking.type'.strip('.')
        for key, item in value.items():
            result, result_path = _find_thinking_config(item, f'{path}.{key}'.strip('.'))
            if result is not None:
                return result, result_path
    elif isinstance(value, list):
        for index, item in enumerate(value):
            result, result_path = _find_thinking_config(item, f'{path}[{index}]')
            if result is not None:
                return result, result_path
    return None, ''


def _patch_openai_reasoning_parser():
    def patch_converter(name: str):
        original = getattr(openai_chat_base, name, None)
        if not original or getattr(original, '_bisheng_reasoning_patched', False):
            return

        def wrapper(*args, **kwargs):
            message = original(*args, **kwargs)
            raw_message = args[0] if args else kwargs.get('_dict') or kwargs.get('message')
            reasoning_content = None
            if isinstance(raw_message, dict):
                reasoning_content = raw_message.get('reasoning_content') or raw_message.get('reasoning')
            if reasoning_content and hasattr(message, 'additional_kwargs'):
                message.additional_kwargs['reasoning_content'] = reasoning_content
            return message

        wrapper._bisheng_reasoning_patched = True
        setattr(openai_chat_base, name, wrapper)

    patch_converter('_convert_delta_to_message_chunk')
    patch_converter('_convert_dict_to_message')


_patch_openai_reasoning_parser()


class ChatOpenAICompatible(ChatOpenAI):
    """
    A ChatOpenAI subclass that ensures compatibility with older parameter names.
    use max_tokens instead of max_completion_tokens.
    """

    def _get_request_payload(
            self,
            input_: LanguageModelInput,
            *,
            stop: Optional[list[str]] = None,
            **kwargs: Any,
    ) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        # max_tokens was deprecated in favor of max_completion_tokens
        # in September 2024 release
        if "max_completion_tokens" in payload:
            payload["max_tokens"] = payload.pop("max_completion_tokens")
        thinking_enabled, thinking_path = _find_thinking_config(payload)
        logger.info(
            'openai compatible request payload thinking enable_thinking={} source={}',
            thinking_enabled,
            thinking_path or 'not_configured',
        )
        return payload
