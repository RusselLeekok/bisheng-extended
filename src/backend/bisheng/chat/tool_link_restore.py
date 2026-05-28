import json
import re
from typing import List
from urllib.parse import urlparse

from langchain_core.messages import BaseMessage, ToolMessage

from bisheng_langchain.gpts.message_types import LiberalToolMessage

MARKDOWN_LINK_PATTERN = re.compile(r'(?<!!)(\[[^\]]+\]\()([^)]+)(\))')
BARE_HTTP_URL_PATTERN = re.compile(r'https?://[^\s)\]]+')


def parse_tool_json_content(content: str):
    try:
        return json.loads(content)
    except Exception:
        return None


def extract_code_interpreter_file_links(messages: List[BaseMessage]) -> List[str]:
    file_links = []
    for message in messages:
        if not isinstance(message, (LiberalToolMessage, ToolMessage)):
            continue
        if getattr(message, 'name', '') != 'bisheng_code_interpreter':
            continue
        tool_result = parse_tool_json_content(str(message.content))
        if not isinstance(tool_result, dict):
            continue
        for file_link in tool_result.get('file_list') or []:
            if isinstance(file_link, str) and file_link not in file_links:
                file_links.append(file_link)
    return file_links


def url_path_basename(url: str) -> str:
    path = urlparse(url).path
    return path.rstrip('/').rsplit('/', 1)[-1]


def restore_tool_file_links(answer: str, messages: List[BaseMessage]) -> str:
    file_links = extract_code_interpreter_file_links(messages)
    if not file_links:
        return answer

    restored_answer = answer
    missing_links = []
    for index, file_link in enumerate(file_links, start=1):
        if file_link in restored_answer:
            continue

        expected_basename = url_path_basename(file_link)
        replaced = False

        def replace_markdown_link(match):
            nonlocal replaced
            if expected_basename and url_path_basename(match.group(2)) == expected_basename:
                replaced = True
                return f'{match.group(1)}{file_link}{match.group(3)}'
            return match.group(0)

        restored_answer = MARKDOWN_LINK_PATTERN.sub(replace_markdown_link, restored_answer)

        if file_link not in restored_answer:
            def replace_bare_url(match):
                nonlocal replaced
                if expected_basename and url_path_basename(match.group(0)) == expected_basename:
                    replaced = True
                    return file_link
                return match.group(0)

            restored_answer = BARE_HTTP_URL_PATTERN.sub(replace_bare_url, restored_answer)

        if not replaced and file_link not in restored_answer:
            label = '下载文件' if len(file_links) == 1 else f'下载文件 {index}'
            missing_links.append(f'[{label}]({file_link})')

    if missing_links:
        restored_answer = '\n\n'.join([restored_answer] + missing_links)
    return restored_answer
