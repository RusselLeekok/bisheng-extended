import re
from datetime import datetime
from typing import Optional, Sequence
from zoneinfo import ZoneInfo

from langchain_core.messages import BaseMessage, SystemMessage

CURRENT_TIME_SYSTEM_PROMPT_MARKER = "_bisheng_current_time_system_prompt"
DEFAULT_TIME_ZONE = "Asia/Shanghai"
CURRENT_TIME_PROMPT_PATTERN = re.compile(
    rf"当前时间：\d{{4}}-\d{{2}}-\d{{2}} \d{{2}}:\d{{2}}:\d{{2}} {re.escape(DEFAULT_TIME_ZONE)}"
)


def build_current_time_system_prompt(now: Optional[datetime] = None) -> str:
    if now is None:
        current_time = datetime.now(ZoneInfo(DEFAULT_TIME_ZONE))
    elif now.tzinfo is None:
        current_time = now.replace(tzinfo=ZoneInfo(DEFAULT_TIME_ZONE))
    else:
        current_time = now.astimezone(ZoneInfo(DEFAULT_TIME_ZONE))
    return f"当前时间：{current_time.strftime('%Y-%m-%d %H:%M:%S')} {DEFAULT_TIME_ZONE}"


def merge_current_time_system_prompt(messages: Sequence[BaseMessage]) -> list[BaseMessage]:
    prompt = build_current_time_system_prompt()
    return merge_system_prompt_text(messages, prompt)


def merge_current_time_into_text(system_prompt: str) -> str:
    current_time_prompt = build_current_time_system_prompt()
    if system_prompt:
        return f"{current_time_prompt}\n\n{system_prompt}"
    return current_time_prompt


def append_current_time_to_prompt(prompt: str, current_time_prompt: Optional[str] = None) -> str:
    current_time_prompt = current_time_prompt or build_current_time_system_prompt()
    if prompt:
        return f"{current_time_prompt}\n\n{prompt}"
    return current_time_prompt


def contains_current_time_prompt_text(content) -> bool:
    if isinstance(content, str):
        return bool(CURRENT_TIME_PROMPT_PATTERN.search(content))
    if isinstance(content, list):
        return any(contains_current_time_prompt_text(_extract_content_text(item)) for item in content)
    return False


def messages_contain_current_time_prompt(messages: Sequence[BaseMessage] | None) -> bool:
    return any(contains_current_time_prompt_text(getattr(message, "content", "")) for message in messages or [])


def merge_system_prompt_text(messages: Sequence[BaseMessage], system_prompt: str) -> list[BaseMessage]:
    if not messages:
        return [_new_current_time_system_message(system_prompt)]

    first_message = messages[0]
    if not isinstance(first_message, SystemMessage):
        return [_new_current_time_system_message(system_prompt), *messages]

    if first_message.additional_kwargs.get(CURRENT_TIME_SYSTEM_PROMPT_MARKER):
        return list(messages)

    merged_content = _merge_content(system_prompt, first_message.content)
    merged_message = _copy_system_message(first_message, merged_content)
    return [merged_message, *messages[1:]]


def _new_current_time_system_message(content: str) -> SystemMessage:
    return SystemMessage(
        content=content,
        additional_kwargs={CURRENT_TIME_SYSTEM_PROMPT_MARKER: True},
    )


def _copy_system_message(message: SystemMessage, content) -> SystemMessage:
    additional_kwargs = dict(message.additional_kwargs or {})
    additional_kwargs[CURRENT_TIME_SYSTEM_PROMPT_MARKER] = True
    update = {
        "content": content,
        "additional_kwargs": additional_kwargs,
    }
    if hasattr(message, "model_copy"):
        return message.model_copy(update=update)
    return message.copy(update=update)


def _merge_content(system_prompt: str, content):
    if isinstance(content, str):
        if content:
            return f"{system_prompt}\n\n{content}"
        return system_prompt
    return [
        {"type": "text", "text": system_prompt},
        *content,
    ]


def _extract_content_text(content) -> str:
    if isinstance(content, dict):
        return content.get("text") or ""
    return str(content or "")
