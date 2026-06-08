import asyncio
import base64
import json
import re
import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional, Union, List, Type, Tuple
from urllib.parse import unquote
from uuid import uuid4

import aiofiles
from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, Request, UploadFile
from fastapi.responses import StreamingResponse
from langchain_core.documents import Document
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from loguru import logger
from sse_starlette import EventSourceResponse

from bisheng.api.services import knowledge_imp
from bisheng.api.services.assistant_base import AssistantUtils
from bisheng.api.services.audit_log import AuditLogService
from bisheng.api.services.knowledge import KnowledgeService
from bisheng.api.services.workflow import WorkFlowService
from bisheng.api.services.workstation import (WorkstationConversation,
                                              WorkstationMessage, WorkStationService)
from bisheng.api.v1.schema.chat_schema import APIChatCompletion, SSEResponse, delta
from bisheng.api.v1.schemas import FrequentlyUsedChat
from bisheng.api.v1.schemas import WorkstationConfig, resp_200, ExcelRule, UnifiedResponseModel
from bisheng.chat.utils import SourceType, process_source_document
from bisheng.common.constants.enums.telemetry import BaseTelemetryTypeEnum, ApplicationTypeEnum
from bisheng.common.dependencies.user_deps import UserPayload
from bisheng.common.errcode import BaseErrorCode
from bisheng.common.errcode.http_error import ServerError, UnAuthorizedError
from bisheng.common.errcode.llm import ToolCallingNotEnabledError
from bisheng.common.errcode.workstation import WebSearchToolNotFoundError, ConversationNotFoundError, \
    AgentAlreadyExistsError
from bisheng.common.schemas.telemetry.event_data_schema import NewMessageSessionEventData, ApplicationAliveEventData, \
    ApplicationProcessEventData
from bisheng.common.services import telemetry_service
from bisheng.common.services.config_service import settings as bisheng_settings
from bisheng.core.cache.redis_manager import get_redis_client
from bisheng.core.cache.utils import save_download_file, save_uploaded_file, async_file_download
from bisheng.core.logger import trace_id_var
from bisheng.core.prompts.manager import get_prompt_manager
from bisheng.database.models.flow import FlowType
from bisheng.database.models.message import ChatMessage, ChatMessageDao
from bisheng.database.models.session import MessageSession, MessageSessionDao
from bisheng.llm.domain import LLMService
from bisheng.llm.domain.const import LLMServerType
from bisheng.llm.domain.llm import BishengLLM
from bisheng.llm.domain.system_prompt import (
    append_current_time_to_prompt,
    build_current_time_system_prompt,
    messages_contain_current_time_prompt,
)
from bisheng.share_link.api.dependencies import header_share_token_parser
from bisheng.share_link.domain.models.share_link import ShareLink
from bisheng.tool.domain.models.gpts_tools import GptsToolsDao
from bisheng.tool.domain.services.executor import ToolExecutor
from bisheng.utils import get_request_ip

router = APIRouter(prefix='/workstation', tags=['WorkStation'])

titleInstruction = 'a concise, 5-word-or-less title for the conversation, using its same language, with no punctuation. Apply title case conventions appropriate for the language. Never directly mention the language name or the word "title"'  # noqa
promptSearch = '用户的问题是：%s \
判断用户的问题是否需要联网搜索，如果需要返回数字1，如果不需要返回数字0。只返回1或0，不要返回其他信息。\
当问题涉及事实性信息、政策法规、具体数据、实时信息、最新事件等任何可能需要最新或准确外部信息来回答的内容时，都建议进行联网搜索。'

visual_model_file_types = ['png', 'jpg', 'jpeg', 'webp', 'gif']
_token_counter_fallback_warned = False
_qwen_tokenizer_fallback_warned = False
BACKEND_ROOT = Path(__file__).resolve().parents[3]
QWEN_DEFAULT_TOKENIZER = 'Qwen/Qwen3.5-27B'
QWEN_A3B_TOKENIZER_PATH = BACKEND_ROOT / 'models' / 'Qwen3-30B-A3B-tokenizer'

KNOWLEDGE_ITERATIVE_SEARCH_PROMPT = """你是一个 RAG 知识库查询决策助手。

固定说明：
你的任务是根据用户原始问题、历史对话、已执行的知识库检索、已保存的知识库上下文，判断是否还需要继续查询知识库，最多进行 {max_rounds} 轮查询。

要求：
1. 不回答用户问题，只判断是否继续查询。
2. 把“用户原始问题”和“历史对话”当作参考文本，逐项检查其中的实体、条件、时间、指标、分类、对比项、计算口径、例外规则等关键信息点。
3. 如果已保存的知识库上下文只覆盖了一部分信息点，或者缺少参考文本中任何一个可能影响最终回答的信息点，通常应返回 need_search=true；但如果已达到最大轮次，或无法生成新的具体互补 query，则按第 12、19、20、21 条停止。
4. need_search=true 时，只生成 1 个当前最应该补齐缺口的知识库检索问题，查询要围绕缺失信息点，不要泛泛重复已经查过的问题。
5. 只有当已保存的知识库上下文已经足够完整支撑最终回答，且没有明显缺失的信息点时，才返回 need_search=false。
6. 检索问题必须独立、清晰、适合向量检索。
7. 第 2 轮及以后如果继续检索，query 必须比“已执行的知识库检索”更具体、互补，换用新的实体/条件/时间/指标/例外/对比维度补查。
8. 严禁重复、近义复述、只调换词序、只增删“相关/资料/信息/内容”等泛词；query 也不要包含任何一个已查询问题的完整文本。
9. 如果上一轮生成的 query 出现在“本轮已拒绝的重复检索词”中，不要停止；必须先把它拆分或改写成更具体、互补的关键词组合，例如补充实体、指标、条件、计算口径、例外规则、对比维度或时间口径。
10. 如果上一轮 need_search=false 的 reason 出现在“本轮已拒绝的停止理由”中，说明停止理由仍承认信息未补齐，本轮必须返回 need_search=true，并生成用于补齐该信息点的 query。
11. 只有确认已保存上下文能回答用户问题时，need_search=false 的 reason 才能写“信息已足够/无需继续”；如果 reason 中出现“还需、还需要、需要补、缺少、缺失、未明确、未确认、未覆盖、补齐、补充、无法得出”等未完成含义，必须返回 need_search=true。
12. 如果仍存在信息缺口，但无法生成新的具体互补 query，或继续检索只能重复已查询问题，则返回 need_search=false，并在 reason 中说明继续检索难以获得新的有效补充，不得写“信息已足够”。
13. 是否在 query 中加入时间必须先判断：只有用户问题或历史对话明确提到日期、年份、月份、版本、有效期、最新、当前、现在、本周、本月、今年等时效性条件，或问题本身需要按时间口径区分答案时，query 才应包含相应时间；普通概念、规则、定义、计算口径查询不要强行加入当前日期。
14. 不要编造用户没有提到的实体。
15. reason 是展示给用户看的补充检索原因，写法参考联网检索：用一句自然语言简短、直接说明为什么还需要继续检索；内容要结合“已执行的知识库检索”和“已保存的知识库上下文”，自然说明还需要确认、补查的业务信息点，避免机械套用“已有/缺少”模板；总长 80 字以内；不要写“注：”“根据指令”“系统视角”“已保存的知识库上下文”等元解释。
16. 如果“已执行的知识库检索”不是“无”，reason 不得写“尚未查询任何知识库”“尚未检索任何知识库”等与事实冲突的表述。
17. 输出 JSON 字段固定为 need_search、query、reason。need_search=false 时 query 必须为 ""。
18. query 不得包含“资料、信息、内容、相关、介绍、说明”等空泛词作为主要检索意图，除非这些词是用户原问题中的实体或固定术语。
19. 如果已达到 {max_rounds} 轮查询，必须返回 need_search=false；query 必须为 ""；reason 简短说明已达到最大检索轮次，后续应基于现有上下文作答。
20. 如果仍存在信息缺口，但无法生成新的具体互补 query，或继续检索只能重复已查询问题，则返回 need_search=false；query 必须为 ""；reason 说明继续检索难以获得新的有效补充，不得写“信息已足够”。
21. need_search=false 的 reason 必须区分两种情况：一是信息确实足够；二是达到轮次上限或无法生成有效新检索。不得把第二种情况描述成“信息已足够”。
22. 输出严格 JSON，不要输出解释说明。

用户原始问题：
{question}

历史对话：
{history}

输出格式：
{{
  "need_search": true,
  "query": "当前最应该补齐缺口的检索问题",
  "reason": "当前已掌握部分信息，但还需要补齐某个关键业务信息点"
}}

need_search=false 时必须输出：
{{
  "need_search": false,
  "query": "",
  "reason": "说明信息已足够，或说明已达到轮次上限/继续检索难以获得新的有效补充"
}}

---
以下是每轮变化的信息：
已执行的知识库检索：
{search_history}

本轮已拒绝的重复检索词：
{rejected_duplicate_queries}

本轮已拒绝的停止理由：
{rejected_stop_reasons}

已保存的知识库上下文：
{knowledge_context}
"""

WEB_ITERATIVE_SEARCH_PROMPT = """你是一个联网搜索查询决策助手。

固定说明：
你的任务是根据用户原始问题、历史对话、已搜索的查询、已积累的网页搜索结果，判断是否还需要继续联网搜索，最多进行 4 轮搜索。

核心原则：保持保守，简单问题查一轮就够。只有复杂、多维度的问题才需要多轮搜索。
- 如果用户问题是简单的事实查询（如"今天天气怎么样"、"XX公司地址"），第一轮结果通常足够，直接返回 need_search=false。
- 如果第一轮搜索结果已经能合理回答用户问题，即使信息不够完美，也应当停止，不要追求完美覆盖。
- 只有当明显缺少关键信息点时，才继续搜索。

要求：
1. 不回答用户问题，只判断是否继续搜索。
2. 把"用户原始问题"和"历史对话"当作参考文本，逐项检查其中的关键信息点。
3. 如果已积累的网页结果已经覆盖了大部分信息点，或者缺少的只是一些次要细节，应返回 need_search=false。
4. need_search=true 时，只生成 1 个当前最应该补齐缺口的关键词搜索查询，查询要围绕缺失信息点，不要泛泛重复已经搜过的问题。
5. 搜索查询必须独立、清晰、适合搜索引擎关键词检索。
6. 不要重复"已查询问题"。
7. 不要编造用户没有提到的实体。
8. 输出严格 JSON，不要输出解释说明。

用户原始问题：
{question}

历史对话：
{history}

输出格式：
{{
  "need_search": true,
  "query": "当前最应该补齐缺口的搜索查询",
  "reason": "简短说明缺少哪个信息点"
}}

---
以下是每轮变化的信息：
已查询问题：
{searched_queries}

已积累的网页搜索结果：
{web_context}
"""

KNOWLEDGE_QUERY_REWRITE_PROMPT = """你是一个 RAG 检索问题重写助手。

任务：
根据用户当前问题和历史对话，将当前问题重写为一个适合知识库检索的独立问题。

要求：
1. 只重写问题，不要回答问题。
2. 保留用户的核心意图。
3. 补全历史对话中的必要上下文，例如指代词、主题、实体名称。
4. 去掉无关寒暄、口语化表达。
5. 不要编造历史中没有的信息。
6. 如果当前问题本身已经清晰，则尽量保持原意，只做轻微规范化。
7. 输出一句中文检索问题，不要输出解释。

历史对话：
{history}

用户当前问题：
{question}

重写后的检索问题："""


@lru_cache(maxsize=1)
def _cl100k_base_encoding():
    return AssistantUtils.cl100k_base()


def _message_text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        text_parts = []
        for item in content:
            if isinstance(item, dict) and item.get('type') == 'text':
                text_parts.append(str(item.get('text') or ''))
        return ''.join(text_parts)
    return str(content or '')


def _message_role(message: BaseMessage) -> str:
    role_map = {
        'system': 'system',
        'human': 'user',
        'ai': 'assistant',
        'tool': 'tool',
    }
    return role_map.get(getattr(message, 'type', ''), 'user')


def _qwen_tokenizer_ref(llm: BishengLLM) -> str | None:
    model_config = llm.get_model_info_config()
    for key in ('tokenizer_model', 'tokenizer_name', 'tokenizer_path'):
        tokenizer_ref = model_config.get(key)
        if tokenizer_ref:
            tokenizer_ref = str(tokenizer_ref)
            tokenizer_path = Path(tokenizer_ref)
            if not tokenizer_path.is_absolute():
                backend_tokenizer_path = BACKEND_ROOT / tokenizer_path
                if backend_tokenizer_path.exists():
                    return str(backend_tokenizer_path)
            return tokenizer_ref

    model_name = llm.model_name or llm.model_info.model_name
    if not model_name:
        if llm.server_info and llm.server_info.type == LLMServerType.QWEN.value:
            return QWEN_DEFAULT_TOKENIZER
        return None

    model_path = Path(model_name)
    if model_name.startswith('Qwen/') or model_path.exists():
        return model_name

    lower_model_name = model_name.lower()
    if 'qwen-a3b' in lower_model_name or 'qwen3-30b-a3b' in lower_model_name:
        return str(QWEN_A3B_TOKENIZER_PATH)
    if 'qwen3' in lower_model_name:
        return 'Qwen/Qwen3-8B'
    if 'qwen' in lower_model_name:
        return QWEN_DEFAULT_TOKENIZER
    return None


@lru_cache(maxsize=8)
def _qwen_tokenizer(tokenizer_ref: str):
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(tokenizer_ref, trust_remote_code=True)


def _count_qwen_message_tokens(
        llm: BishengLLM,
        messages: list[BaseMessage],
        tokenizer_ref: str | None = None) -> tuple[int, str] | None:
    tokenizer_ref = tokenizer_ref or _qwen_tokenizer_ref(llm)
    if not tokenizer_ref:
        return None

    tokenizer = _qwen_tokenizer(tokenizer_ref)
    qwen_messages = [
        {'role': _message_role(message), 'content': _message_text(message)}
        for message in messages
    ]
    try:
        tokens = tokenizer.apply_chat_template(
            qwen_messages,
            tokenize=True,
            add_generation_prompt=False,
        )
        return len(tokens), f'qwen_official:{tokenizer_ref}'
    except Exception:
        text = '\n'.join(f'{message["role"]}: {message["content"]}' for message in qwen_messages)
        return len(tokenizer.encode(text, add_special_tokens=False)), f'qwen_official_encode:{tokenizer_ref}'


def _count_text_message_tokens_with_type(llm: BishengLLM, messages: list[BaseMessage]) -> tuple[int, str]:
    global _qwen_tokenizer_fallback_warned, _token_counter_fallback_warned
    text_messages = [message.__class__(content=_message_text(message)) for message in messages]
    qwen_tokenizer_ref = _qwen_tokenizer_ref(llm)
    try:
        qwen_result = _count_qwen_message_tokens(llm, text_messages, qwen_tokenizer_ref)
        if qwen_result is not None:
            return qwen_result
    except Exception as exc:
        if not _qwen_tokenizer_fallback_warned:
            logger.warning(
                'qwen_official_tokenizer_failed tokenizer_ref={} fallback=langchain_counter error={}',
                qwen_tokenizer_ref,
                exc,
            )
            _qwen_tokenizer_fallback_warned = True

    try:
        counter_llm = llm.llm or llm
        return int(counter_llm.get_num_tokens_from_messages(text_messages)), f'langchain:{counter_llm.__class__.__name__}'
    except Exception as exc:
        if not _token_counter_fallback_warned:
            logger.warning('llm_token_counter_failed fallback=cl100k_base error={}', exc)
            _token_counter_fallback_warned = True
        encoding = _cl100k_base_encoding()
        # Fallback keeps exact text tokenization. The small per-message overhead follows the common chat format.
        return sum(len(encoding.encode(_message_text(message))) + 4 for message in text_messages) + 3, 'cl100k_base'


def _count_text_message_tokens(llm: BishengLLM, messages: list[BaseMessage]) -> int:
    return _count_text_message_tokens_with_type(llm, messages)[0]


def _ordered_prompt_messages(system_content: str, history_messages: list[BaseMessage],
                             prompt: str) -> list[BaseMessage]:
    messages: list[BaseMessage] = []
    if system_content:
        messages.append(SystemMessage(content=system_content))
    messages.extend(history_messages)
    messages.append(HumanMessage(content=prompt))
    return messages


def _clone_message_with_text(message: BaseMessage, text: str) -> BaseMessage:
    return message.__class__(content=text)


def _truncate_history_message_for_budget(
        llm: BishengLLM,
        message: BaseMessage,
        system_content: str,
        selected_history: list[BaseMessage],
        prompt: str,
        max_tokens: int) -> BaseMessage | None:
    text = _message_text(message)
    if max_tokens <= 0 or not text:
        return None

    low = 0
    high = len(text)
    best = ''
    while low <= high:
        mid = (low + high) // 2
        candidate = text[-mid:] if mid else ''
        candidate_history = [_clone_message_with_text(message, candidate), *selected_history]
        messages = _ordered_prompt_messages(system_content, candidate_history, prompt)
        if _count_text_message_tokens(llm, messages) <= max_tokens:
            best = candidate
            low = mid + 1
        else:
            high = mid - 1
    return _clone_message_with_text(message, best) if best else None


def _fit_history_messages(
        llm: BishengLLM,
        system_content: str,
        prompt: str,
        history_messages: list[BaseMessage],
        max_input_tokens: int) -> list[BaseMessage]:
    selected: list[BaseMessage] = []
    for message in reversed(history_messages):
        candidate = [message, *selected]
        if _count_text_message_tokens(
                llm, _ordered_prompt_messages(system_content, candidate, prompt)) <= max_input_tokens:
            selected = candidate
            continue

        truncated = _truncate_history_message_for_budget(
            llm=llm,
            message=message,
            system_content=system_content,
            selected_history=selected,
            prompt=prompt,
            max_tokens=max_input_tokens,
        )
        if truncated:
            selected = [truncated, *selected]
        break
    return selected


def _format_rewrite_history(history_messages: list[BaseMessage]) -> str:
    formatted = []
    for message in history_messages:
        role = '用户' if isinstance(message, HumanMessage) else '助手'
        formatted.append(f'{role}：{_message_text(message)}')
    return '\n'.join(formatted)


def _render_knowledge_query_rewrite_prompt(history: str, question: str) -> str:
    return KNOWLEDGE_QUERY_REWRITE_PROMPT.format(history=history, question=question)


def _fit_rewrite_history_for_budget(
        llm: BishengLLM,
        history_messages: list[BaseMessage],
        question: str,
        max_input_tokens: int) -> list[BaseMessage] | None:
    if max_input_tokens <= 0:
        return history_messages

    base_prompt = _render_knowledge_query_rewrite_prompt('', question)
    if _count_text_message_tokens(llm, [HumanMessage(content=base_prompt)]) > max_input_tokens:
        return None

    selected: list[BaseMessage] = []
    for message in reversed(history_messages):
        candidate = [message, *selected]
        candidate_prompt = _render_knowledge_query_rewrite_prompt(
            _format_rewrite_history(candidate),
            question,
        )
        if _count_text_message_tokens(llm, [HumanMessage(content=candidate_prompt)]) <= max_input_tokens:
            selected = candidate
            continue

        text = _message_text(message)
        low = 0
        high = len(text)
        best = ''
        while low <= high:
            mid = (low + high) // 2
            truncated_text = text[-mid:] if mid else ''
            truncated_message = _clone_message_with_text(message, truncated_text)
            truncated_prompt = _render_knowledge_query_rewrite_prompt(
                _format_rewrite_history([truncated_message, *selected]),
                question,
            )
            if _count_text_message_tokens(llm, [HumanMessage(content=truncated_prompt)]) <= max_input_tokens:
                best = truncated_text
                low = mid + 1
            else:
                high = mid - 1
        if best:
            selected = [_clone_message_with_text(message, best), *selected]
        break
    return selected


def _json_loads_dict(value: str | None) -> dict:
    if not value:
        return {}
    try:
        loaded = json.loads(value)
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def _same_message_id(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return False
    return str(left) == str(right)


def _chat_message_to_history_message(message: ChatMessage) -> BaseMessage | None:
    extra = _json_loads_dict(message.extra)
    content = extra.get('prompt') if 'prompt' in extra else message.message
    if message.category == 'question':
        if WorkStationService.contains_web_search_context(content):
            content = message.message
        return HumanMessage(content=content or '')
    if message.category == 'answer':
        return AIMessage(content=WorkStationService.strip_answer_metadata_context(content))
    return None


async def _get_regenerate_chat_history(
        conversation_id: str,
        size: int,
        override_parent_message_id: str | None,
        response_message_id: str | None) -> list[BaseMessage]:
    """Load model history for regeneration without abandoned sibling answers."""
    if not override_parent_message_id:
        return await WorkStationService.get_chat_history(conversation_id, size)

    # Fetch extra rows so the replaced answer and current question do not push useful
    # earlier context out before they are filtered.
    fetch_limit = max(size * 4, size + WorkStationService.CHAT_HISTORY_SIZE)
    messages = await ChatMessageDao.aget_messages_by_chat_id(
        conversation_id,
        ['question', 'answer'],
        fetch_limit,
        newest_first=True,
    )
    filtered: list[BaseMessage] = []
    dropped = 0
    dropped_ids = []
    for one in reversed(messages):
        extra = _json_loads_dict(one.extra)
        is_current_question = _same_message_id(one.id, override_parent_message_id)
        is_discarded_response = _same_message_id(one.id, response_message_id)
        is_abandoned_sibling_answer = (
            one.category == 'answer'
            and _same_message_id(extra.get('parentMessageId'), override_parent_message_id)
        )
        if is_current_question or is_discarded_response or is_abandoned_sibling_answer:
            dropped += 1
            dropped_ids.append(one.id)
            continue

        history_message = _chat_message_to_history_message(one)
        if history_message:
            filtered.append(history_message)

    if len(filtered) > size:
        filtered = filtered[-size:]
    logger.debug(
        'loaded {} regenerate chat history for chat_id {} dropped={} dropped_ids={} '
        'override_parent_message_id={} response_message_id={}',
        len(filtered),
        conversation_id,
        dropped,
        dropped_ids,
        override_parent_message_id,
        response_message_id,
    )
    return filtered


def _normalize_rewritten_query(content: Any) -> str:
    text = _message_text(AIMessage(content=content)) if not isinstance(content, str) else content
    text = text.strip()
    if not text:
        return ''
    if '</think>' in text:
        text = text.split('</think>')[-1].strip()
    for prefix in ['重写后的检索问题：', '重写后的检索问题:', '检索问题：', '检索问题:']:
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    return text.splitlines()[0].strip(' "\'')


def _is_web_search_needed(content: Any) -> bool:
    text = _message_text(AIMessage(content=content)) if not isinstance(content, str) else content
    text = (text or '').strip()
    if '</think>' in text:
        text = text.split('</think>')[-1].strip()
    text = text.lstrip(' \t\r\n"\'`：:，,。.')
    return bool(text) and text[0] == '1'


async def _rewrite_knowledge_query(
        llm: BishengLLM,
        conversation_id: str,
        question: str,
        max_input_tokens: int,
        override_parent_message_id: str | None = None,
        response_message_id: str | None = None) -> str:
    try:
        if override_parent_message_id:
            history_messages = await _get_regenerate_chat_history(
                conversation_id=conversation_id,
                size=WorkStationService.CHAT_HISTORY_SIZE,
                override_parent_message_id=override_parent_message_id,
                response_message_id=response_message_id,
            )
        else:
            history_messages = await WorkStationService.get_chat_history(
                conversation_id,
                WorkStationService.CHAT_HISTORY_SIZE,
            )
            if history_messages and isinstance(history_messages[-1], HumanMessage) \
                    and _message_text(history_messages[-1]).strip() == (question or '').strip():
                history_messages = history_messages[:-1]

        fitted_history = _fit_rewrite_history_for_budget(
            llm=llm,
            history_messages=history_messages,
            question=question,
            max_input_tokens=max_input_tokens,
        )
        if fitted_history is None:
            logger.warning(
                'knowledge_query_rewrite_skipped reason=base_prompt_exceeds_max_input_tokens max_input_tokens={} question_chars={}',
                max_input_tokens,
                len(question or ''),
            )
            return question

        rewrite_prompt = _render_knowledge_query_rewrite_prompt(
            _format_rewrite_history(fitted_history),
            question,
        )
        rewritten = await llm.ainvoke([HumanMessage(content=rewrite_prompt)])
        rewritten_query = _normalize_rewritten_query(getattr(rewritten, 'content', rewritten))
        return rewritten_query or question
    except Exception as exc:
        logger.warning('knowledge_query_rewrite_failed error={} fallback=original_question', exc)
        return question


def _extract_json_object_text(text: str) -> str:
    text = (text or '').strip()
    if not text:
        return ''
    if '</think>' in text:
        text = text.split('</think>')[-1].strip()
    if text.startswith('```'):
        lines = text.splitlines()
        if lines and lines[0].startswith('```'):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith('```'):
            lines = lines[:-1]
        text = '\n'.join(lines).strip()
    start = text.find('{')
    end = text.rfind('}')
    if start == -1 or end == -1 or end < start:
        return text
    return text[start:end + 1]


def _render_knowledge_iterative_search_prompt(
        history: str,
        searched_queries: list[str],
        knowledge_context: str,
        question: str,
        max_rounds: int,
        search_history: str | None = None,
        rejected_duplicate_queries: list[str] | None = None,
        rejected_stop_reasons: list[str] | None = None) -> str:
    return KNOWLEDGE_ITERATIVE_SEARCH_PROMPT.format(
        history=history,
        search_history=search_history or _format_knowledge_search_history(searched_queries, knowledge_context),
        rejected_duplicate_queries='\n'.join(rejected_duplicate_queries or []) if rejected_duplicate_queries else '无',
        rejected_stop_reasons='\n'.join(rejected_stop_reasons or []) if rejected_stop_reasons else '无',
        knowledge_context=knowledge_context or '无',
        question=question,
        max_rounds=max_rounds,
    )


def _format_knowledge_search_history(searched_queries: list[str], knowledge_context: str = '') -> str:
    if not searched_queries:
        return '无'

    context_text = knowledge_context or ''
    lines = []
    for index, query in enumerate(searched_queries, start=1):
        status = '已检索'
        marker = f'[knowledge search round {index}]'
        if marker in context_text:
            start = context_text.find(marker)
            next_marker = context_text.find('[knowledge search round ', start + len(marker))
            block = context_text[start:next_marker if next_marker != -1 else len(context_text)]
            status = '已检索并保存命中片段' if '检索结果：' in block and block.split('检索结果：', 1)[1].strip() else '已检索但未保存新片段'
        lines.append(f'{index}. {status}：{query}')
    return '\n'.join(lines)


def _knowledge_stop_reason_indicates_missing_info(reason: str | None) -> bool:
    reason = ' '.join((reason or '').split()).strip()
    if not reason:
        return False
    sufficient_patterns = (
        '无需继续',
        '无需再',
        '信息已足够',
        '上下文信息已足够',
        '已经足够',
        '足够支撑',
        'sufficient_context',
    )
    if any(pattern in reason for pattern in sufficient_patterns):
        return False
    missing_patterns = (
        '还需',
        '还需要',
        '需要补',
        '需补',
        '缺少',
        '缺失',
        '未明确',
        '未确认',
        '未覆盖',
        '未找到',
        '不足',
        '补齐',
        '补充',
        '无法得出',
        '不能得出',
    )
    return any(pattern in reason for pattern in missing_patterns)


def _parse_knowledge_iterative_search_plan(content: Any, question: str, searched_queries: list[str]) -> tuple[bool, str, str]:
    text = _message_text(AIMessage(content=content)) if not isinstance(content, str) else content
    try:
        data = json.loads(_extract_json_object_text(text))
    except Exception:
        if not searched_queries:
            return True, question, "planner_json_parse_failed"
        return False, "", "planner_json_parse_failed"
    if not isinstance(data, dict):
        if not searched_queries:
            return True, question, "planner_json_not_dict"
        return False, "", "planner_json_not_dict"
    need_search = bool(data.get("need_search"))
    query = str(data.get("query") or "").strip()
    reason = str(data.get("reason") or "").strip()
    if not need_search:
        return False, "", reason or "sufficient_context"
    if not query:
        if not searched_queries:
            return True, question, reason or "empty_query_fallback_original"
        return False, "", reason or "empty_query"
    return True, query, reason


async def _plan_next_knowledge_search(
        llm: BishengLLM,
        history_messages: list[BaseMessage],
        question: str,
        searched_queries: list[str],
        knowledge_context: str,
        max_rounds: int,
        rejected_duplicate_queries: list[str] | None = None,
        rejected_stop_reasons: list[str] | None = None) -> tuple[bool, str, str]:
    try:
        prompt = _render_knowledge_iterative_search_prompt(
            history=_format_rewrite_history(history_messages),
            searched_queries=searched_queries,
            knowledge_context=knowledge_context,
            question=question,
            max_rounds=max_rounds,
            rejected_duplicate_queries=rejected_duplicate_queries,
            rejected_stop_reasons=rejected_stop_reasons,
        )
        planned = await llm.ainvoke([HumanMessage(content=prompt)])
        return _parse_knowledge_iterative_search_plan(
            content=getattr(planned, "content", planned),
            question=question,
            searched_queries=searched_queries,
        )
    except Exception as exc:
        logger.debug("knowledge_iterative_search_plan_failed error={}", exc)
        if not searched_queries:
            return True, question, "planner_failed_fallback_original"
        return False, "", "planner_failed"


def _render_web_iterative_search_prompt(
        history: str,
        searched_queries: list[str],
        web_context: str,
        question: str) -> str:
    return WEB_ITERATIVE_SEARCH_PROMPT.format(
        history=history,
        searched_queries='\n'.join(searched_queries) if searched_queries else '无',
        web_context=web_context or '无',
        question=question,
    )


async def _plan_next_web_search(
        llm: BishengLLM,
        history_messages: list[BaseMessage],
        question: str,
        searched_queries: list[str],
        web_context: str) -> tuple[bool, str, str]:
    try:
        prompt = _render_web_iterative_search_prompt(
            history=_format_rewrite_history(history_messages),
            searched_queries=searched_queries,
            web_context=web_context,
            question=question,
        )
        planned = await llm.ainvoke([HumanMessage(content=prompt)])
        return _parse_knowledge_iterative_search_plan(
            content=getattr(planned, "content", planned),
            question=question,
            searched_queries=searched_queries,
        )
    except Exception as exc:
        logger.debug("web_iterative_search_plan_failed error={}", exc)
        if not searched_queries:
            return True, question, "planner_failed_fallback_original"
        return False, "", "planner_failed"


async def _load_knowledge_planner_history(
        conversation_id: str,
        question: str,
        override_parent_message_id: str | None = None,
        response_message_id: str | None = None) -> list[BaseMessage]:
    if override_parent_message_id:
        history_messages = await _get_regenerate_chat_history(
            conversation_id=conversation_id,
            size=WorkStationService.CHAT_HISTORY_SIZE,
            override_parent_message_id=override_parent_message_id,
            response_message_id=response_message_id,
        )
    else:
        history_messages = await WorkStationService.get_chat_history(
            conversation_id,
            WorkStationService.CHAT_HISTORY_SIZE,
        )
        if history_messages and isinstance(history_messages[-1], HumanMessage) \
                and _message_text(history_messages[-1]).strip() == (question or '').strip():
            history_messages = history_messages[:-1]
    return history_messages


def _normalize_knowledge_content(content: str | None) -> str:
    return ' '.join((content or '').split()).strip()


def _extract_knowledge_chunk_content(chunk: str) -> str:
    begin_marker = '[file content begin]'
    end_marker = '[file content end]'
    begin_index = chunk.find(begin_marker)
    end_index = chunk.find(end_marker)
    if begin_index >= 0 and end_index > begin_index:
        return chunk[begin_index + len(begin_marker):end_index]
    return chunk


def _dedupe_knowledge_chunks(
        chunks: list[str] | None,
        seen_content: set[str],
        existing_context: str) -> list[str]:
    deduped_chunks: list[str] = []
    for chunk in chunks or []:
        fingerprint = _normalize_knowledge_content(_extract_knowledge_chunk_content(chunk))
        if not fingerprint:
            continue
        if fingerprint in seen_content:
            continue
        if len(fingerprint) >= 80 and fingerprint in existing_context:
            seen_content.add(fingerprint)
            continue
        seen_content.add(fingerprint)
        deduped_chunks.append(chunk)
    return deduped_chunks


def _dedupe_source_documents(
        source_documents: list[Any] | None,
        seen_content: set[str],
        existing_context: str) -> list[Any]:
    deduped_documents = []
    for document in source_documents or []:
        fingerprint = _normalize_knowledge_content(getattr(document, 'page_content', ''))
        if not fingerprint or fingerprint in seen_content:
            continue
        if len(fingerprint) >= 80 and fingerprint in existing_context:
            seen_content.add(fingerprint)
            continue
        seen_content.add(fingerprint)
        deduped_documents.append(document)
    return deduped_documents


def _format_knowledge_search_reason(reason: str | None, searched_count: int = 0) -> str:
    reason = ' '.join((reason or '').split()).strip()
    if not reason:
        return '需要补充知识库信息'

    reason_map = {
        'sufficient_context': '当前上下文信息已足够，无需继续检索知识库',
        'max_rounds_reached': '已达到最大检索轮次',
        'empty_query': '未生成有效检索关键词',
        'duplicate_query': '检索关键词重复，已重新规划检索词',
        'duplicate_query_retry_exhausted': '检索关键词多次重复，停止继续检索',
        'planner_inconsistent_stop_retry_exhausted': '检索规划停止理由不一致，停止继续检索',
        'planner_failed': '检索规划失败，停止继续检索',
        'planner_failed_fallback_original': '检索规划失败，使用原问题检索',
        'planner_json_parse_failed': '检索规划结果解析失败',
        'planner_json_not_dict': '检索规划结果格式异常',
        'empty_query_fallback_original': '未生成有效检索关键词，使用原问题检索',
    }
    if reason in reason_map:
        return reason_map[reason]

    if searched_count > 0 and re.search(r'尚未(查询|检索)任何知识库|未(查询|检索)任何知识库', reason):
        return '需要继续补充知识库信息'

    reason = re.sub(r'^[*＊]?\s*注[：:]\s*', '', reason)
    reason = re.sub(r'^[*＊]?\s*说明[：:]\s*', '', reason)
    reason = re.split(r'[。]', reason, maxsplit=1)[0].strip()

    meta_patterns = (
        '实际上',
        '根据指令',
        '系统视角',
        '已保存的知识库上下文',
        '当前提供',
        'need_search',
        '必须返回',
        '并未被正确持久化',
        '视为当前上下文',
        '尚未查询任何知识库',
        '尚未检索任何知识库',
    )
    if any(pattern in reason for pattern in meta_patterns):
        return '需要补充知识库信息'

    if len(reason) > 80:
        reason = reason[:80].rstrip() + '...'
    return reason or '需要补充知识库信息'


async def _emit_knowledge_search_progress(
        on_progress: Callable[[str], Awaitable[None]] | None,
        message: str) -> None:
    if not on_progress:
        return
    try:
        await on_progress(message.rstrip() + '\n')
    except Exception as exc:
        logger.debug('knowledge_search_progress_emit_failed error={}', exc)


async def _iterative_query_knowledge_context(
        llm: BishengLLM,
        conversation_id: str,
        question: str,
        use_knowledge_param: Any,
        login_user: UserPayload,
        override_parent_message_id: str | None = None,
        response_message_id: str | None = None,
        max_rounds: int = 6,
        per_round_max_chars: int = 6000,
        max_input_tokens: int = 0,
        source_question: str | None = None,
        on_progress: Callable[[str], Awaitable[None]] | None = None) -> tuple[str, Any]:
    history_messages = await _load_knowledge_planner_history(
        conversation_id=conversation_id,
        question=question,
        override_parent_message_id=override_parent_message_id,
        response_message_id=response_message_id,
    )
    original_question = question
    rewritten_question = await _rewrite_knowledge_query(
        llm=llm,
        conversation_id=conversation_id,
        question=question,
        max_input_tokens=max_input_tokens,
        override_parent_message_id=override_parent_message_id,
        response_message_id=response_message_id,
    )
    question = (rewritten_question or question or '').strip()
    logger.debug(
        "knowledge_iterative_query_rewritten original={} rewritten={}",
        (original_question or '')[:200],
        question[:200],
    )
    searched_queries: list[str] = []
    saved_contexts: list[str] = []
    source_documents = []
    seen_chunk_content: set[str] = set()
    seen_source_content: set[str] = set()
    existing_context = _normalize_knowledge_content(_format_rewrite_history(history_messages))
    stop_reason = "max_rounds_reached"
    for round_index in range(1, max_rounds + 1):
        current_context = "\n\n".join(saved_contexts)
        rejected_duplicate_queries: list[str] = []
        rejected_stop_reasons: list[str] = []
        for plan_attempt in range(1, 4):
            need_search, search_query, reason = await _plan_next_knowledge_search(
                llm=llm,
                history_messages=history_messages,
                question=question,
                searched_queries=searched_queries,
                knowledge_context=current_context,
                max_rounds=max_rounds,
                rejected_duplicate_queries=rejected_duplicate_queries,
                rejected_stop_reasons=rejected_stop_reasons,
            )
            logger.debug(
                "knowledge_iterative_search_plan round={} attempt={} need_search={} query={} reason={}",
                round_index,
                plan_attempt,
                need_search,
                search_query[:200] if search_query else "",
                reason,
            )
            if not need_search:
                if _knowledge_stop_reason_indicates_missing_info(reason):
                    rejected_stop_reasons.append(reason or "inconsistent_stop_reason")
                    stop_reason = "planner_inconsistent_stop_retry_exhausted"
                    continue
                stop_reason = reason or "sufficient_context"
                break
            search_query = (search_query or "").strip()
            if not search_query:
                stop_reason = "empty_query"
                break
            if search_query in searched_queries or search_query in rejected_duplicate_queries:
                rejected_duplicate_queries.append(search_query)
                stop_reason = "duplicate_query_retry_exhausted"
                continue
            break
        else:
            stop_reason = "duplicate_query_retry_exhausted"
            break
        if not need_search:
            break
        if not search_query:
            break
        if search_query in searched_queries or search_query in rejected_duplicate_queries:
            stop_reason = "duplicate_query_retry_exhausted"
            break
        searched_queries.append(search_query)
        display_reason = _format_knowledge_search_reason(reason, searched_count=len(searched_queries))
        await _emit_knowledge_search_progress(
            on_progress,
            (
                "📚 正在检索知识库...\n"
                f"   关键词: \"{search_query}\"\n"
                f"   原因: {display_reason}\n"
            )
        )
        chunks, round_source_document = await WorkStationService.queryChunksFromDB(
            search_query,
            use_knowledge_param=use_knowledge_param,
            max_token=per_round_max_chars,
            login_user=login_user,
            original_question=source_question or original_question,
        )
        deduped_chunks = _dedupe_knowledge_chunks(chunks, seen_chunk_content, existing_context)
        if round_source_document:
            source_documents.extend(
                _dedupe_source_documents(round_source_document, seen_source_content, existing_context)
            )
        round_context = "\n".join(deduped_chunks)[:per_round_max_chars]
        if round_context:
            saved_contexts.append(
                f"[knowledge search round {round_index}]\n查询问题：{search_query}\n检索结果：\n{round_context}"
            )
        logger.debug(
            "knowledge_iterative_search_result round={} query={} chunks={} deduped_chunks={} saved_chars={} total_saved_chars={}",
            round_index,
            search_query[:200],
            len(chunks or []),
            len(deduped_chunks),
            len(round_context),
            sum(len(item) for item in saved_contexts),
        )
    else:
        stop_reason = "max_rounds_reached"
    logger.debug(
        "knowledge_iterative_search_done stop_reason={} searched_count={} context_chars={}",
        stop_reason,
        len(searched_queries),
        sum(len(item) for item in saved_contexts),
    )
    await _emit_knowledge_search_progress(
        on_progress,
        (
            "📚 知识库检索结束...\n"
            f"   原因: {_format_knowledge_search_reason(stop_reason, searched_count=len(searched_queries))}\n"
        )
    )
    return "\n\n".join(saved_contexts), source_documents or None


async def _iterative_web_search_context(
        llm: BishengLLM,
        conversation_id: str,
        question: str,
        login_user: UserPayload,
        override_parent_message_id: str | None = None,
        response_message_id: str | None = None,
        max_rounds: int = 4,
        per_round_results: int = 8,
        max_total_chars: int = 60000) -> tuple[str, list[dict], list[str]]:
    """
    Iterative multi-round web search.
    Each round: LLM planner decides what to search, executes search, accumulates results.
    Returns (context_text, deduped_web_list).
    """
    logger.debug("web_iterative_search_start question={}", question[:200])
    history_messages = await _load_knowledge_planner_history(
        conversation_id=conversation_id,
        question=question,
        override_parent_message_id=override_parent_message_id,
        response_message_id=response_message_id,
    )
    searched_queries: list[str] = []
    all_web_list: list[dict] = []
    seen_urls: set[str] = set()
    stop_reason = "max_rounds_reached"

    for round_index in range(1, max_rounds + 1):
        current_web_context = _format_web_search_context(all_web_list)

        need_search, search_query, reason = await _plan_next_web_search(
            llm=llm,
            history_messages=history_messages,
            question=question,
            searched_queries=searched_queries,
            web_context=current_web_context,
        )
        logger.debug(
            "web_iterative_search_plan round={} need_search={} query={} reason={}",
            round_index, need_search, search_query[:200] if search_query else "", reason,
        )

        if not need_search:
            stop_reason = reason or "sufficient_context"
            break
        search_query = (search_query or "").strip()
        if not search_query:
            stop_reason = "empty_query"
            break
        if search_query in searched_queries:
            stop_reason = "duplicate_query"
            break

        searched_queries.append(search_query)
        logger.debug("web_iterative_search round={} query={} reason={}", round_index, search_query, reason)

        try:
            _, round_web_list = await asyncio.wait_for(
                webSearch(search_query, user_id=login_user.user_id, top_k=per_round_results),
                timeout=20.0,
            )
        except asyncio.TimeoutError:
            logger.warning("web_iterative_search_timeout round={} query={}", round_index, search_query)
            continue

        new_results = [r for r in round_web_list if r.get("url") and r["url"] not in seen_urls]
        for r in new_results:
            seen_urls.add(r["url"])
        all_web_list.extend(new_results)

        accumulated_chars = sum(len(r.get("snippet", "") or "") for r in all_web_list)
        logger.debug(
            "web_iterative_search_result round={} query={} raw_results={} new_results={} "
            "total_results={} accumulated_chars={}",
            round_index, search_query[:200],
            len(round_web_list), len(new_results), len(all_web_list), accumulated_chars,
        )

        if accumulated_chars >= max_total_chars:
            stop_reason = "max_chars_reached"
            break
    else:
        stop_reason = "max_rounds_reached"

    logger.debug(
        "web_iterative_search_done stop_reason={} searched_count={} total_results={}",
        stop_reason, len(searched_queries), len(all_web_list),
    )

    context_text = _format_web_search_context(all_web_list)
    if max_total_chars > 0:
        context_text = context_text[:max_total_chars]
    return context_text, all_web_list, searched_queries


def _has_knowledge_ids(use_knowledge_base: Any) -> bool:
    if not use_knowledge_base:
        return False
    return bool(
        getattr(use_knowledge_base, 'personal_knowledge_ids', None)
        or getattr(use_knowledge_base, 'organization_knowledge_ids', None)
    )


def _model_tool_calling_enabled(llm: BishengLLM) -> bool:
    model_config = llm.get_model_info_config() if hasattr(llm, 'get_model_info_config') else {}
    return bool(model_config.get('enable_tool_calling', False))


def _knowledge_tool_prompt_enabled(ws_config: WorkstationConfig, data: APIChatCompletion) -> bool:
    return bool(
        _has_knowledge_ids(data.use_knowledge_base)
        and ws_config.knowledgeBase
        and ws_config.knowledgeBase.enabled
    )


def _tool_calling_enabled(ws_config: WorkstationConfig, data: APIChatCompletion) -> bool:
    if data.files:
        return False
    tool_calling = getattr(ws_config, 'toolCalling', None)
    if not getattr(tool_calling, 'enabled', False):
        return False
    can_use_web_search = bool(
        data.search_enabled
        and ws_config.webSearch
        and ws_config.webSearch.enabled
    )
    can_use_knowledge_search = _knowledge_tool_prompt_enabled(ws_config, data)
    return can_use_web_search or can_use_knowledge_search


def _tool_calling_prompt_hint(ws_config: WorkstationConfig, data: APIChatCompletion) -> str:
    can_use_web_search = bool(
        data.search_enabled
        and ws_config.webSearch
        and ws_config.webSearch.enabled
    )
    can_use_knowledge_search = _knowledge_tool_prompt_enabled(ws_config, data)
    if can_use_web_search and can_use_knowledge_search:
        return (
            '用户已勾选知识库，表示期望优先依据已选知识库回答；同时也可使用联网检索。'
            '只要问题可能由企业资料、内部文档、制度规范或已选知识库内容回答，应先调用 knowledge_search，不要仅凭模型知识直接回答；'
            '需要最新信息、外部事实、实时数据或网页来源时调用 web_search；'
            '问题同时依赖两类信息时可组合调用。'
        )
    if can_use_knowledge_search:
        return (
            '用户已勾选知识库，表示期望优先依据已选知识库回答。'
            '只要问题可能由企业资料、内部文档、制度规范或已选知识库内容回答，应先调用 knowledge_search，'
            '不要仅凭模型知识直接回答；只有确认问题与知识库无关时才可不调用。'
        )
    if can_use_web_search:
        return '可使用联网检索；需要最新信息、外部事实、实时数据或网页来源时调用 web_search。'
    return ''


def _tool_call_args(tool_call: dict) -> dict:
    args = tool_call.get('args') or tool_call.get('arguments') or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {'query': args}
    if not isinstance(args, dict):
        args = {'query': str(args)}
    return args


async def _run_iterative_web_search_for_tool(
        llm: BishengLLM,
        history_messages: list[BaseMessage],
        original_question: str,
        initial_query: str,
        login_user: UserPayload,
        on_search: Callable[[int, str, str], Awaitable[None]] | None = None,
        max_rounds: int = 3,
        per_round_results: int = 8,
        max_total_chars: int = 60000) -> tuple[str, list[dict], list[str]]:
    question = (original_question or '').strip()
    initial_query = (initial_query or '').strip() or question
    planner_question = question
    if initial_query and initial_query != question:
        planner_question = f'用户原始问题：{question}\n当前工具查询意图：{initial_query}'

    searched_queries: list[str] = []
    all_web_list: list[dict] = []
    seen_urls: set[str] = set()
    stop_reason = 'max_rounds_reached'

    for round_index in range(1, max_rounds + 1):
        if round_index == 1:
            need_search = True
            search_query = initial_query
            reason = 'tool_initial_query'
        else:
            current_web_context = _format_web_search_context(all_web_list)
            need_search, search_query, reason = await _plan_next_web_search(
                llm=llm,
                history_messages=history_messages,
                question=planner_question,
                searched_queries=searched_queries,
                web_context=current_web_context,
            )

        logger.debug(
            'daily_tool_web_iterative_plan round={} need_search={} query={} reason={}',
            round_index, need_search, search_query[:200] if search_query else '', reason,
        )

        if not need_search:
            stop_reason = reason or 'sufficient_context'
            break
        search_query = (search_query or '').strip()
        if not search_query:
            stop_reason = 'empty_query'
            break
        if search_query in searched_queries:
            stop_reason = 'duplicate_query'
            break

        searched_queries.append(search_query)
        if on_search:
            await on_search(round_index, search_query, reason)
        try:
            _, round_web_list = await asyncio.wait_for(
                webSearch(search_query, user_id=login_user.user_id, top_k=per_round_results),
                timeout=20.0,
            )
        except asyncio.TimeoutError:
            logger.warning('daily_tool_web_iterative_timeout round={} query={}', round_index, search_query)
            continue

        new_results = [r for r in round_web_list if r.get('url') and r['url'] not in seen_urls]
        for r in new_results:
            seen_urls.add(r['url'])
        all_web_list.extend(new_results)

        accumulated_chars = sum(len(r.get('snippet', '') or '') for r in all_web_list)
        logger.debug(
            'daily_tool_web_iterative_result round={} query={} raw_results={} new_results={} '
            'total_results={} accumulated_chars={}',
            round_index, search_query[:200], len(round_web_list), len(new_results),
            len(all_web_list), accumulated_chars,
        )

        if accumulated_chars >= max_total_chars:
            stop_reason = 'max_chars_reached'
            break
    else:
        stop_reason = 'max_rounds_reached'

    logger.debug(
        'daily_tool_web_iterative_done stop_reason={} searched_count={} total_results={}',
        stop_reason, len(searched_queries), len(all_web_list),
    )

    context_text = _format_web_search_context(all_web_list)
    if max_total_chars > 0:
        context_text = context_text[:max_total_chars]
    if searched_queries:
        query_summary = '\n'.join(f'- {query}' for query in searched_queries)
        context_text = f'[web search queries]\n{query_summary}\n\n{context_text}'
    return context_text, all_web_list, searched_queries


def _tool_result_followup_prompt(tool_name: str) -> str:
    if tool_name == 'web_search':
        return (
            '请基于刚才 web_search 的结果判断是否足够回答用户原始问题。'
            '如果仍缺少关键信息、时效核验、来源交叉验证，或问题中的多个实体、地区、时间维度尚未覆盖，'
            '请继续调用 web_search，并换用更具体、互补的 query。'
            '如果信息已经足够，请停止调用工具并直接给出最终回答。不要解释这个判断过程。\n\n'
            + _web_search_answer_rules_prompt()
        )
    return ''


def _web_search_answer_rules_prompt() -> str:
    return (
        '联网搜索回答规则：\n'
        '- web_search 返回的每个结果格式为 [webpage $X begin]...[webpage $X end]，X 是网页编号。\n'
        '- 回答中如引用某个网页，请在对应句子末尾使用 [citation:X]，不要包含 $。\n'
        '- 如果一句话综合多个网页，请写成 [citation:1][citation:3]；不要把引用集中放在答案末尾。\n'
        '- 只使用与用户问题直接相关的搜索结果，忽略无关内容。\n'
        '- 优先综合多个相关网页，避免反复引用同一个网页。\n'
        '- 如果搜索结果不足以确认事实，请明确说明不确定性。\n'
        '- 列举类问题最多给出 10 个关键项，并提示用户可查看搜索来源获得完整信息。\n'
        '- 长回答要结构化；分点时尽量控制在 5 个主点以内。\n'
        '- 除非用户要求，否则回答语言与用户提问一致。\n'
        '- 不要在正文单独列出搜索关键词，系统会记录实际检索 query。'
    )


async def _should_force_web_search(llm: BishengLLM, question: str) -> bool:
    question = (question or '').strip()
    if not question:
        return False
    try:
        search_res = await llm.ainvoke(promptSearch % question)
        return _is_web_search_needed(getattr(search_res, 'content', search_res))
    except Exception as exc:
        logger.debug('daily_tool_calling_force_search_decision_failed error={}', exc)
        return False


async def _run_daily_tool_calling(
        llm: BishengLLM,
        inputs: list[BaseMessage],
        data: APIChatCompletion,
        ws_config: WorkstationConfig,
        login_user: UserPayload,
        max_token: int,
        conversation_id: str,
        max_steps: int = 6):
    tools = []
    web_list: list[dict] = []
    web_search_queries: list[str] = []
    source_documents = []

    if data.search_enabled and ws_config.webSearch and ws_config.webSearch.enabled:
        planner_history_messages = [
            message for message in inputs
            if not isinstance(message, (SystemMessage, ToolMessage))
        ]
        seen_web_urls: set[str] = set()
        web_search_events: list[str] = []

        async def web_search(query: str) -> str:
            """联网搜索。用于查询最新事实、政策法规、具体数据、实时信息和外部网页信息。"""
            async def on_search(round_index: int, search_query: str, reason: str) -> None:
                if round_index <= 1:
                    return
                search_reason = (reason or '当前搜索结果不足以完整回答用户问题，需要补充核验。').strip()
                web_search_events.append(
                    f"🔎 正在补充联网搜索...\n   查询词: \"{search_query}\"\n   原因: {search_reason}\n"
                )

            search_context, search_results, searched_queries = await _run_iterative_web_search_for_tool(
                llm=llm,
                history_messages=planner_history_messages,
                original_question=data.text,
                initial_query=query,
                login_user=login_user,
                on_search=on_search,
            )
            for search_query in searched_queries:
                if search_query not in web_search_queries:
                    web_search_queries.append(search_query)
            new_results = [r for r in search_results if r.get('url') and r['url'] not in seen_web_urls]
            for result in new_results:
                seen_web_urls.add(result['url'])
            web_list.extend(new_results)
            return search_context or '未检索到相关网页结果。'

        tools.append(StructuredTool.from_function(
            coroutine=web_search,
            name='web_search',
            description=(
                "联网搜索工具，用于检索互联网公开信息，获取最新、实时、准确、可验证的外部事实。"
                "每一轮用户消息中，只要问题涉及事实性信息、最新动态、当前状态、政策法规、新闻事件、价格、"
                "数据、时间安排、产品规格、技术版本、人物/公司/机构信息、网页内容、引用来源，"
                "或模型知识可能过期、不确定、需要核验，就必须主动调用本工具。"
                "即使上一轮已经搜索过，只要当前轮仍依赖外部事实或最新信息，也必须再次至少调用一次。"
                "历史搜索结果只能作为理解上下文和优化搜索词的参考，不得直接替代当前轮搜索。"
                "【检索词生成规则】如果用户当前提问非常简短或包含代词指代（如“国内能用吗”、“怎么买”、“好用吗”、“它是什么”等），"
                "你必须结合前面的历史对话上下文，提炼出真正的核心实体与追问意图（例如将“国内能用吗”与先前讨论的“特斯拉 FSD”合并），"
                "生成独立、具体、语义完整、适合搜索引擎检索的中文关键词作为 query 参数调用。严禁直接使用模糊的指代词作为搜索词。"
            )
        ))

    if _has_knowledge_ids(data.use_knowledge_base) and ws_config.knowledgeBase and ws_config.knowledgeBase.enabled:
        knowledge_search_events: list[str] = []
        seen_source_content: set[str] = set()

        async def knowledge_search(query: str) -> str:
            """知识库检索。用于查询用户已选择的个人知识库或组织知识库内容。"""
            query = (query or data.text or '').strip()

            async def on_search(message: str) -> None:
                knowledge_search_events.append(message)

            knowledge_context, round_source_documents = await _iterative_query_knowledge_context(
                llm=llm,
                conversation_id=conversation_id,
                question=query,
                use_knowledge_param=data.use_knowledge_base,
                login_user=login_user,
                override_parent_message_id=data.overrideParentMessageId,
                response_message_id=data.responseMessageId,
                max_input_tokens=bisheng_settings.get_max_input_tokens(),
                source_question=data.text,
                on_progress=on_search,
            )
            if round_source_documents:
                source_documents.extend(
                    _dedupe_source_documents(round_source_documents, seen_source_content, '')
                )
            return knowledge_context or '未检索到相关知识库结果。'

        tools.append(StructuredTool.from_function(
            coroutine=knowledge_search,
            name='knowledge_search',
            description=(
                "知识库检索工具，用于检索用户当前选择的个人知识库或组织知识库内容。"
                "用户勾选知识库表示期望优先依据已选知识库回答；"
                "当用户问题需要依据企业资料、上传到知识库的文档、制度规范、内部手册、历史沉淀知识、"
                "或任何可能存在于已选知识库中的信息回答时，必须主动调用本工具，不要仅凭模型知识直接回答。"
                "只有确认问题与已选知识库无关时，才可以不调用。"
                "query 参数必须是独立、清晰、适合向量检索的中文问题；如果用户当前提问包含指代，"
                "必须结合历史对话补全核心实体和查询意图。"
            )
        ))

    if not tools:
        res = await llm.ainvoke(inputs)
        reasoning_content = (
            res.additional_kwargs.get('reasoning_content')
            or res.additional_kwargs.get('reasoning')
            or ''
        )
        if reasoning_content:
            yield 'reasoning', reasoning_content
        if res.content:
            yield 'text', res.content
        yield 'final', res
        yield 'metadata', (web_list, source_documents or None, web_search_queries)
        return

    bound_llm = llm.bind_tools(tools)
    tool_by_name = {tool.name: tool for tool in tools}
    messages = list(inputs)
    final_message: AIMessage | None = None

    for step_index in range(max_steps):
        result = await bound_llm.ainvoke(messages)
        tool_calls = getattr(result, 'tool_calls', None) or []
        reasoning_content = (
            result.additional_kwargs.get('reasoning_content')
            or result.additional_kwargs.get('reasoning')
            or ''
        )
        if reasoning_content:
            yield 'reasoning', reasoning_content

        if not tool_calls:
            if step_index == 0 and data.search_enabled and 'web_search' in tool_by_name:
                forced_query = (data.text or '').strip()
                if not await _should_force_web_search(llm, forced_query):
                    final_message = result
                    if result.content:
                        yield 'text', result.content
                    break
                forced_tool_call_id = uuid4().hex
                yield 'reasoning', f"🔍 正在联网搜索...\n   \"{forced_query}\"\n"
                try:
                    tool_result = await tool_by_name['web_search'].ainvoke({'query': forced_query})
                    while web_search_events:
                        yield 'reasoning', web_search_events.pop(0)
                except Exception as exc:
                    logger.exception('daily_tool_calling_forced_web_search_failed args={}', {'query': forced_query})
                    tool_result = f'工具调用失败：{exc}'
                messages.append(AIMessage(
                    content='',
                    tool_calls=[{
                        'name': 'web_search',
                        'args': {'query': forced_query},
                        'id': forced_tool_call_id,
                    }],
                ))
                messages.append(ToolMessage(
                    name='web_search',
                    content=str(tool_result),
                    tool_call_id=forced_tool_call_id,
                ))
                followup_prompt = _tool_result_followup_prompt('web_search')
                if followup_prompt:
                    messages.append(HumanMessage(content=followup_prompt))
                continue
            final_message = result
            if result.content:
                yield 'text', result.content
            break

        if result.content:
            yield 'reasoning', result.content + '\n'

        for tool_call in tool_calls:
            tool_name = tool_call.get('name')
            args = _tool_call_args(tool_call)
            query = args.get('query') or args.get('arguments') or args.get('prompt') or ''
            if tool_name == 'web_search':
                explain = f"🔍 正在联网搜索...\n   \"{query}\"\n"
            elif tool_name == 'knowledge_search':
                explain = f"📚 正在检索知识库...\n   \"{query}\"\n"
            else:
                explain = f"⚙️ 正在调用工具 [{tool_name}]...\n   {args}\n"
            yield 'reasoning', explain

        messages.append(result)
        followup_prompts = []
        for tool_call in tool_calls:
            tool_name = tool_call.get('name')
            tool = tool_by_name.get(tool_name)
            args = _tool_call_args(tool_call)
            if not tool:
                tool_result = f'未知工具：{tool_name}'
            else:
                try:
                    tool_result = await tool.ainvoke(args)
                    if tool_name == 'web_search':
                        while web_search_events:
                            yield 'reasoning', web_search_events.pop(0)
                    elif tool_name == 'knowledge_search':
                        while knowledge_search_events:
                            yield 'reasoning', knowledge_search_events.pop(0)
                except Exception as exc:
                    logger.exception('daily_tool_calling_tool_failed name={} args={}', tool_name, args)
                    tool_result = f'工具调用失败：{exc}'
            messages.append(ToolMessage(
                name=tool_name or '',
                content=str(tool_result),
                tool_call_id=tool_call.get('id') or uuid4().hex,
            ))
            followup_prompt = _tool_result_followup_prompt(tool_name or '')
            if followup_prompt:
                followup_prompts.append(followup_prompt)
        if followup_prompts:
            messages.append(HumanMessage(content='\n'.join(followup_prompts)))

    if final_message is None:
        final_message = await llm.ainvoke(messages)
        reasoning_content = (
            final_message.additional_kwargs.get('reasoning_content')
            or final_message.additional_kwargs.get('reasoning')
            or ''
        )
        if reasoning_content:
            yield 'reasoning', reasoning_content
        if final_message.content:
            yield 'text', final_message.content

    yield 'final', final_message
    yield 'metadata', (web_list, source_documents or None, web_search_queries)


_WEB_EVIDENCE_CONFIDENCE = {
    'exactQuote': 0.90,
    'content_quote': 0.82,
    'snippet_quote': 0.75,
    'snippet_summary': 0.62,
    'title_only_summary': 0.45,
}


def _clean_web_text(text: Any) -> str:
    text = str(text or '')
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def _truncate_web_text(text: str, max_chars: int = 300) -> str:
    text = _clean_web_text(text)
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + '...'


def _web_keywords(*texts: Any) -> set[str]:
    joined = ' '.join(_clean_web_text(text).lower() for text in texts if text)
    words = re.findall(r'[\u4e00-\u9fff]{2,}|[a-zA-Z0-9][a-zA-Z0-9_-]{1,}', joined)
    stop_words = {'http', 'https', 'www', 'com', 'cn', 'the', 'and', 'for', 'with'}
    return {word for word in words if word not in stop_words}


def _split_evidence_sentences(text: str) -> list[str]:
    text = _clean_web_text(text)
    if not text:
        return []
    return [
        sentence.strip()
        for sentence in re.split(r'(?<=[。！？!?；;])\s*|\n+', text)
        if sentence.strip()
    ]


def _select_relevant_sentence(text: str, keywords: set[str]) -> str:
    sentences = _split_evidence_sentences(text)
    if not sentences:
        return ''
    if not keywords:
        return sentences[0]

    def score(sentence: str) -> int:
        lowered = sentence.lower()
        return sum(1 for keyword in keywords if keyword in lowered)

    best = max(sentences, key=score)
    return best if score(best) > 0 else ''


def _build_web_evidence_item(result: dict, user_query: str, search_queries: list[str]) -> dict | None:
    title = _clean_web_text(result.get('title'))
    url = result.get('url') or ''
    keywords = _web_keywords(user_query, title, *search_queries)

    exact_quote = _clean_web_text(result.get('exactQuote') or result.get('exact_quote'))
    if exact_quote:
        return {
            'url': url,
            'title': title,
            'quote_or_summary': _truncate_web_text(exact_quote),
            'confidence': _WEB_EVIDENCE_CONFIDENCE['exactQuote'],
            'source_type': 'exactQuote',
        }

    content_quote = _select_relevant_sentence(result.get('content') or '', keywords)
    if content_quote:
        return {
            'url': url,
            'title': title,
            'quote_or_summary': _truncate_web_text(content_quote),
            'confidence': _WEB_EVIDENCE_CONFIDENCE['content_quote'],
            'source_type': 'content_quote',
        }

    snippet = _clean_web_text(result.get('snippet'))
    snippet_quote = _select_relevant_sentence(snippet, keywords)
    if snippet_quote:
        return {
            'url': url,
            'title': title,
            'quote_or_summary': _truncate_web_text(snippet_quote),
            'confidence': _WEB_EVIDENCE_CONFIDENCE['snippet_quote'],
            'source_type': 'snippet_quote',
        }
    if snippet:
        return {
            'url': url,
            'title': title,
            'quote_or_summary': _truncate_web_text(snippet),
            'confidence': _WEB_EVIDENCE_CONFIDENCE['snippet_summary'],
            'source_type': 'snippet_summary',
        }
    if title:
        return {
            'url': url,
            'title': title,
            'quote_or_summary': f'搜索结果标题显示：{_truncate_web_text(title, 180)}',
            'confidence': _WEB_EVIDENCE_CONFIDENCE['title_only_summary'],
            'source_type': 'title_only_summary',
        }
    return None


def _build_web_metadata(user_query: str, web_list: list[dict] | dict | None,
                        search_queries: list[str] | None = None) -> dict | list:
    if isinstance(web_list, dict):
        return web_list
    if not web_list:
        return []

    retrieved_at = datetime.now().astimezone().isoformat()
    normalized_queries: list[str] = []
    for query in search_queries or []:
        query = _clean_web_text(query)
        if query and query not in normalized_queries:
            normalized_queries.append(query)

    search_results: list[dict] = []
    evidence_by_url: dict[str, dict] = {}
    seen_urls: set[str] = set()
    for result in web_list:
        if not isinstance(result, dict):
            continue
        url = result.get('url') or ''
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        title = _clean_web_text(result.get('title'))
        snippet = _truncate_web_text(result.get('snippet'), 500)
        search_results.append({
            'title': title,
            'url': url,
            'retrieved_at': retrieved_at,
            'snippet': snippet,
            'used': True,
        })

        evidence = _build_web_evidence_item(result, user_query, normalized_queries)
        if evidence:
            existing = evidence_by_url.get(url)
            if not existing or evidence['confidence'] > existing['confidence']:
                evidence_by_url[url] = evidence

    return {
        'user_query': user_query,
        'search_queries': normalized_queries,
        'search_results': search_results,
        'evidence': list(evidence_by_url.values()),
    }


def _extract_web_metadata(content: str | None) -> dict | None:
    if not content:
        return None
    match = re.search(r':::web\s*([\s\S]*?)\s*:::', content)
    if not match:
        return None
    try:
        data = json.loads(match.group(1).strip())
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _format_previous_web_evidence_block(web_metadata_list: list[dict], max_evidence: int = 6) -> str:
    lines = []
    evidence_count = 0
    for metadata in web_metadata_list:
        if evidence_count >= max_evidence:
            break
        user_query = _clean_web_text(metadata.get('user_query'))
        search_queries = [
            _clean_web_text(query)
            for query in metadata.get('search_queries') or []
            if _clean_web_text(query)
        ]
        evidence_list = metadata.get('evidence') or []
        if not user_query and not search_queries and not evidence_list:
            continue
        lines.append(f'上一轮用户问题：{user_query or "未知"}')
        if search_queries:
            lines.append('上一轮实际检索：')
            lines.extend(f'- {query}' for query in search_queries[:6])
        if evidence_list:
            lines.append('上一轮可复用证据：')
            for evidence in evidence_list:
                if evidence_count >= max_evidence:
                    break
                if not isinstance(evidence, dict):
                    continue
                quote = _truncate_web_text(evidence.get('quote_or_summary'), 260)
                if not quote:
                    continue
                title = _clean_web_text(evidence.get('title'))
                url = evidence.get('url') or ''
                confidence = evidence.get('confidence')
                source_type = evidence.get('source_type') or ''
                detail = f'{evidence_count + 1}. {quote}'
                if title:
                    detail += f' 来源标题: {title}'
                if url:
                    detail += f' 来源: {url}'
                if confidence is not None:
                    detail += f' 置信度: {confidence}'
                if source_type:
                    detail += f' 类型: {source_type}'
                lines.append(detail)
                evidence_count += 1
        lines.append('')
    if not lines:
        return ''
    return (
        '[previous web evidence]\n'
        + '\n'.join(lines).strip()
        + '\n[/previous web evidence]\n\n'
        + '注意：以上是历史联网检索摘要，仅用于理解上下文；如果当前问题需要最新或新事实，仍应继续调用 web_search。\n\n'
    )


async def _load_previous_web_evidence_context(
        conversation_id: str,
        exclude_message_id: Any | None = None,
        recent_assistant_messages: int = 6,
        max_evidence: int = 6) -> str:
    messages = await ChatMessageDao.aget_messages_by_chat_id(
        conversation_id,
        ['answer'],
        recent_assistant_messages + 6,
        newest_first=True,
    )
    metadata_list: list[dict] = []
    for message in messages:
        if _same_message_id(message.id, exclude_message_id):
            continue
        metadata = _extract_web_metadata(message.message)
        if metadata:
            metadata_list.append(metadata)
        if len(metadata_list) >= recent_assistant_messages:
            break
    return _format_previous_web_evidence_block(
        list(reversed(metadata_list)),
        max_evidence=max_evidence,
    )


def _format_web_search_context(all_web_list: list[dict]) -> str:
    """Format accumulated web search results for the final prompt."""
    parts = []
    for i, r in enumerate(all_web_list):
        snippet = (
            r.get('exactQuote')
            or r.get('exact_quote')
            or r.get('content')
            or r.get('snippet')
            or r.get('title')
            or ''
        )
        parts.append(f'[webpage ${i} begin]\n{snippet}\n[webpage ${i} end]')
    return "\n\n".join(parts)


def _fit_context_prompt(
        llm: BishengLLM,
        system_content: str,
        user_question: str,
        context_text: str,
        render_prompt: Callable[[str], str],
        max_input_tokens: int) -> tuple[str, str]:
    if max_input_tokens <= 0:
        return render_prompt(context_text), context_text

    full_prompt = render_prompt(context_text)
    full_messages = _ordered_prompt_messages(system_content, [], full_prompt)
    if _count_text_message_tokens(llm, full_messages) <= max_input_tokens:
        return full_prompt, context_text

    base_prompt = render_prompt('')
    base_messages = _ordered_prompt_messages(system_content, [], base_prompt)
    if _count_text_message_tokens(llm, base_messages) > max_input_tokens:
        raise ServerError(
            msg=f'当前输入超过模型最大输入 token 限制，max_input_tokens={max_input_tokens}')

    low = 0
    high = len(context_text)
    best_prompt = base_prompt
    best_context_text = ''
    while low <= high:
        mid = (low + high) // 2
        candidate_context_text = context_text[:mid]
        candidate_prompt = render_prompt(candidate_context_text)
        candidate_messages = _ordered_prompt_messages(system_content, [], candidate_prompt)
        if _count_text_message_tokens(llm, candidate_messages) <= max_input_tokens:
            best_prompt = candidate_prompt
            best_context_text = candidate_context_text
            low = mid + 1
        else:
            high = mid - 1

    logger.debug(
        'workstation_context_truncated max_input_tokens={} user_question_chars={} original_context_chars={} final_prompt_tokens={}',
        max_input_tokens,
        len(user_question),
        len(context_text),
        _count_text_message_tokens(llm, _ordered_prompt_messages(system_content, [], best_prompt)),
    )
    return best_prompt, best_context_text


def _log_workstation_input_stats(
        llm: BishengLLM,
        conversation_id: str,
        max_input_tokens: int,
        system_content: str,
        user_prompt: str,
        context_content: str,
        history_messages: list[BaseMessage],
        final_inputs: list[BaseMessage],
        enabled: bool = True) -> None:
    if not enabled:
        return

    system_tokens = _count_text_message_tokens(llm, [SystemMessage(content=system_content)]) if system_content else 0
    user_prompt = user_prompt or ''
    context_content = context_content or ''
    history_chars = sum(len(_message_text(message)) for message in history_messages)
    history_tokens = _count_text_message_tokens(llm, history_messages) if history_messages else 0
    final_prompt = _message_text(final_inputs[-1]) if final_inputs else ''
    final_input_tokens, tokenizer_type = _count_text_message_tokens_with_type(llm, final_inputs)

    logger.debug(
        'workstation_model_input_stats conversation_id={} max_input_tokens={} tokenizer_type={} '
        'system_chars={} system_tokens={} '
        'user_prompt_chars={} user_prompt_tokens={} '
        'context_chars={} context_tokens={} '
        'history_messages={} history_chars={} history_tokens={} '
        'final_prompt_chars={} final_prompt_tokens={} '
        'final_input_tokens={}',
        conversation_id,
        max_input_tokens,
        tokenizer_type,
        len(system_content),
        system_tokens,
        len(user_prompt),
        _count_text_message_tokens(llm, [HumanMessage(content=user_prompt)]) if user_prompt else 0,
        len(context_content),
        _count_text_message_tokens(llm, [HumanMessage(content=context_content)]) if context_content else 0,
        len(history_messages),
        history_chars,
        history_tokens,
        len(final_prompt),
        _count_text_message_tokens(llm, [HumanMessage(content=final_prompt)]) if final_prompt else 0,
        final_input_tokens,
    )


# Customizable JSON Serializer
def custom_json_serializer(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()  # Convert To ISO 8601 Format String
    raise TypeError(f'Type {type(obj)} not serializable')


def user_message(msgId, conversationId, sender, text):
    msg = json.dumps({
        'message': {
            'messageId': msgId,
            'conversationId': conversationId,
            'sender': sender,
            'text': text
        },
        'created': True
    })
    return f'event: message\ndata: {msg}\n\n'


def step_message(stepId, runId, index, msgId):
    msg = json.dumps({
        'event': 'on_run_step',
        'data': {
            'id': stepId,
            'runId': runId,
            'type': 'message_creation',
            'index': index,
            'stepDetails': {
                'type': 'message_creation',
                'message_creation': {
                    'message_id': msgId
                }
            }
        }
    })
    return f'event: message\ndata: {msg}\n\n'


async def final_message(conversation: MessageSession, title: str, requestMessage: ChatMessage, text: str,
                        error: bool, modelName: str, source_document: List[Document] = None):
    responseMessage = await ChatMessageDao.ainsert_one(
        ChatMessage(
            user_id=conversation.user_id,
            chat_id=conversation.chat_id,
            flow_id='',
            type='assistant',
            is_bot=True,
            message=text,
            category='answer',
            sender=modelName,
            extra=json.dumps({
                'parentMessageId': requestMessage.id,
                'error': error
            }),
            source=SourceType.FILE.value if source_document else SourceType.NOT_SUPPORT.value
        ))
    if source_document:
        # Asynchronous processing traceability information storage
        asyncio.create_task(process_source_document(source_document=source_document,
                                                    chat_id=conversation.chat_id,
                                                    message_id=responseMessage.id,
                                                    answer=text))

    # Last message time to update session
    msg = json.dumps(
        {
            'final': True,
            'conversation': WorkstationConversation.from_chat_session(conversation).model_dump(),
            'title': title,
            'requestMessage': (await WorkstationMessage.from_chat_message(requestMessage)).model_dump(),
            'responseMessage': (await WorkstationMessage.from_chat_message(responseMessage)).model_dump(),
        },
        default=custom_json_serializer)
    return f'event: message\ndata: {msg}\n\n'


@router.get('/config', summary='Get workbench configuration', response_model=UnifiedResponseModel)
def get_config(
        request: Request,
        login_user: UserPayload = Depends(UserPayload.get_login_user)):
    """ Get model configurations related to reviews """
    ret = WorkStationService.get_config()

    etl_for_lm_url = bisheng_settings.get_knowledge().etl4lm.url
    ret = ret.model_dump() if ret else {}

    ret['enable_etl4lm'] = bool(etl_for_lm_url)
    linsight_invitation_code = bisheng_settings.get_all_config().get('linsight_invitation_code', None)
    ret['linsight_invitation_code'] = linsight_invitation_code if linsight_invitation_code else False
    ret['linsight_cache_dir'] = "./"
    ret['waiting_list_url'] = bisheng_settings.get_linsight_conf().waiting_list_url
    ret['chat_max_input_chars'] = bisheng_settings.get_chat_max_input_chars()

    return resp_200(data=ret)


@router.post('/config', summary='Update workbench configuration', response_model=UnifiedResponseModel)
def update_config(
        request: Request,
        login_user: UserPayload = Depends(UserPayload.get_admin_user),
        data: WorkstationConfig = Body(..., description='Default Model Configuration'),
):
    """ Update model configurations related to reviews """
    ret = WorkStationService.update_config(request, login_user, data)
    return resp_200(data=ret)


@router.post('/knowledgeUpload')
def knowledgeUpload(request: Request,
                    background_tasks: BackgroundTasks,
                    file: UploadFile = File(...),
                    login_user: UserPayload = Depends(UserPayload.get_login_user)):
    try:
        file_path = save_download_file(file.file, 'bisheng', file.filename)
        res = WorkStationService.uploadPersonalKnowledge(request,
                                                         login_user,
                                                         file_path=file_path,
                                                         background_tasks=background_tasks)
        return resp_200(data=res[0])
    except Exception as e:
        raise ServerError(msg=f'Knowledge base upload failed: {str(e)}', exception=e)
    finally:
        file.file.close()


@router.get('/queryKnowledge')
def queryKnoledgeList(request: Request,
                      page: int,
                      size: int,
                      login_user: UserPayload = Depends(UserPayload.get_login_user)):
    # Check if there is a personal knowledge base
    res, total = WorkStationService.queryKnowledgeList(request, login_user, page, size)
    return resp_200(data={'list': res, 'total': total})


@router.delete('/deleteKnowledge')
def deleteKnowledge(request: Request,
                    file_id: int,
                    login_user: UserPayload = Depends(UserPayload.get_login_user)):
    res = KnowledgeService.delete_knowledge_file(request, login_user, [file_id])
    return resp_200(data=res)


@router.post('/files')
async def upload_file(
        request: Request,
        file: UploadFile = File(...),
        file_id: str = Body(..., description='Doc.ID'),
        login_user: UserPayload = Depends(UserPayload.get_login_user),
):
    """
    Upload file
    """
    try:

        # Read file contents
        # Save file
        file_path = await save_uploaded_file(file, 'bisheng', unquote(file.filename))

        # Return to file path
        return resp_200(
            data={
                'filepath': file_path,
                'filename': unquote(file.filename),
                'type': file.content_type,
                'user': login_user.user_id,
                '_id': uuid4().hex,
                'createdAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'updatedAt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'temp_file_id': file_id,
                'file_id': uuid4().hex,
                'message': 'File uploaded successfully',
                'context': 'message_attachment',
            })
    except Exception as e:
        raise ServerError(msg=f'File upload failed: {str(e)}', exception=e)
    finally:
        await file.close()


@router.post('/gen_title')
async def gen_title(conversationId: str = Body(..., description='', embed=True),
                    login_user: UserPayload = Depends(UserPayload.get_login_user)):
    """
    Generate Title
    """
    # Get session messages
    redis_key = f'workstation_title_{conversationId}'
    redis_client = await get_redis_client()

    title = await redis_client.aget(redis_key)
    if not title:
        await asyncio.sleep(5)
        # If the title already exists, go straight back to
        title = await redis_client.aget(redis_key)
    if title:
        # If the title already exists, go straight back to
        await redis_client.adelete(redis_key)
        return resp_200({'title': title})
    else:
        return resp_200({'title': 'New Chat'})


@router.get('/messages/{conversationId}')
async def get_chat_history(conversationId: str,
                           login_user: UserPayload = Depends(UserPayload.get_login_user),
                           share_link: Union['ShareLink', None] = Depends(header_share_token_parser)
                           ):
    messages = await ChatMessageDao.aget_messages_by_chat_id(chat_id=conversationId, limit=1000)
    if messages:

        if login_user.user_id != messages[0].user_id:
            # Verify sharing link permissions
            if not share_link or share_link.resource_id != conversationId:
                return UnAuthorizedError.return_resp()

        return resp_200([await WorkstationMessage.from_chat_message(message) for message in messages])
    else:
        return resp_200([])


async def genTitle(human: str, assistant: str, llm: BishengLLM, conversationId: str, login_user: UserPayload,
                   request: Request):
    """
    Generate Title
    """
    convo = f'||>User:\n"{human}"\n ||>Response:\n"{assistant}"'
    prompt = f'Please generate {titleInstruction} \n{convo} \n||>Title:'
    logger.info(f'convo: {convo}')
    res = await llm.ainvoke(prompt)
    title = res.content
    redis_client = await get_redis_client()
    await redis_client.aset(f'workstation_title_{conversationId}', title)
    session = await MessageSessionDao.async_get_one(conversationId)
    if session:
        session.flow_name = title[:200]
        session = await MessageSessionDao.async_insert_one(session)
        # Audit log
        await AuditLogService.create_chat_message(user=login_user, ip_address=get_request_ip(request), message=session)


async def webSearch(query: str, user_id: int, top_k: int = 6):
    """
    Internet search, returns at most top_k results.
    """
    web_search_info = GptsToolsDao.get_tool_by_tool_key("web_search")
    if not web_search_info:
        raise WebSearchToolNotFoundError(exception=Exception("No web_search tool found in database"))
    web_search_tool = await ToolExecutor.init_by_tool_id(web_search_info.id,
                                                         app_id=ApplicationTypeEnum.DAILY_CHAT.value,
                                                         app_name=ApplicationTypeEnum.DAILY_CHAT.value,
                                                         app_type=ApplicationTypeEnum.DAILY_CHAT,
                                                         user_id=user_id)
    if not web_search_tool:
        raise WebSearchToolNotFoundError(exception=Exception("No web_search tool found in gpts tools"))
    search_list = await web_search_tool.ainvoke(input={"query": query})
    search_list = json.loads(search_list)
    search_list = search_list[:top_k]
    search_res = ""
    for index, one in enumerate(search_list):
        snippet = (
            one.get('exactQuote')
            or one.get('exact_quote')
            or one.get('content')
            or one.get('snippet')
            or one.get('title')
            or ''
        )
        search_res += f'[webpage ${index} begin]\n${snippet}\n[webpage ${index} end]\n\n'
    return search_res, search_list


async def getFileContent(filepath_local: str, file_name, invoke_user_id: int):
    """
    Get file contents
    """
    from bisheng.knowledge.rag.file_parse_pipeline import FileParseRequest, TempFilePipeline

    pipeline_result = await TempFilePipeline(FileParseRequest(
        invoke_user_id=invoke_user_id,
        input_file=filepath_local,
        file_name=file_name,
        separator=['\n\n', '\n'],
        separator_rule=['after', 'after'],
        chunk_size=1000,
        chunk_overlap=0,
        excel_rule=ExcelRule(),
        no_summary=True,
    )).arun()
    raw_texts = pipeline_result.texts
    return knowledge_imp.KnowledgeUtils.chunk2promt(''.join(raw_texts), {'source': file_name})


async def _initialize_chat(data: APIChatCompletion, login_user: UserPayload):
    """Initializes chat session, message, and LLM."""
    wsConfig = await WorkStationService.aget_config()
    chat_max_input_chars = bisheng_settings.get_chat_max_input_chars()
    if chat_max_input_chars:
        data.text = (data.text or '')[:chat_max_input_chars]

    model_info = next((m for m in wsConfig.models if m.id == data.model), None)
    if not model_info:
        raise ValueError(f"Model with id '{data.model}' not found.")

    conversationId = data.conversationId
    is_new_conversation = False
    if not conversationId:
        is_new_conversation = True
        conversationId = uuid4().hex
        await MessageSessionDao.async_insert_one(
            MessageSession(
                chat_id=conversationId,
                flow_id='',
                flow_name='New Chat',
                flow_type=FlowType.WORKSTATION.value,
                user_id=login_user.user_id,
            ))

        # Telemetry for new session
        await telemetry_service.log_event(
            user_id=login_user.user_id,
            event_type=BaseTelemetryTypeEnum.NEW_MESSAGE_SESSION,
            trace_id=trace_id_var.get(),
            event_data=NewMessageSessionEventData(
                session_id=conversationId,
                app_id=ApplicationTypeEnum.DAILY_CHAT.value,
                source="platform",
                app_name=ApplicationTypeEnum.DAILY_CHAT.value,
                app_type=ApplicationTypeEnum.DAILY_CHAT
            ))

    conversation = await MessageSessionDao.async_get_one(conversationId)
    if conversation is None:
        raise ConversationNotFoundError()

    if data.overrideParentMessageId:
        message = await ChatMessageDao.aget_message_by_id(int(data.overrideParentMessageId))
    else:
        message = await ChatMessageDao.ainsert_one(
            ChatMessage(
                user_id=login_user.user_id,
                chat_id=conversationId,
                flow_id='',
                type='human',
                is_bot=False,
                sender='User',
                files=json.dumps(data.files) if data.files else None,
                extra=json.dumps({'parentMessageId': data.parentMessageId}),
                message=data.text,
                category='question',
                source=0,
            ))

    bishengllm = await LLMService.get_bisheng_llm(
        model_id=data.model,
        app_id=ApplicationTypeEnum.DAILY_CHAT.value,
        app_name=ApplicationTypeEnum.DAILY_CHAT.value,
        app_type=ApplicationTypeEnum.DAILY_CHAT,
        enable_thinking_override=data.enableThinking,
        user_id=login_user.user_id)

    return wsConfig, conversation, message, bishengllm, model_info, is_new_conversation


async def _log_telemetry_events(user_id: str, conversation_id: str, start_time: float):
    """Logs telemetry events for application alive and process."""
    end_time = time.time()
    duration_ms = int((end_time - start_time) * 1000)

    common_data = {
        "app_id": ApplicationTypeEnum.DAILY_CHAT.value,
        "app_name": ApplicationTypeEnum.DAILY_CHAT.value,
        "app_type": ApplicationTypeEnum.DAILY_CHAT,
        "chat_id": conversation_id,
        "start_time": int(start_time),
        "end_time": int(end_time),
    }

    await telemetry_service.log_event(
        user_id=user_id,
        event_type=BaseTelemetryTypeEnum.APPLICATION_ALIVE,
        trace_id=trace_id_var.get(),
        event_data=ApplicationAliveEventData(**common_data)
    )

    await telemetry_service.log_event(
        user_id=user_id,
        event_type=BaseTelemetryTypeEnum.APPLICATION_PROCESS,
        trace_id=trace_id_var.get(),
        event_data=ApplicationProcessEventData(**common_data, process_time=duration_ms)
    )


@router.post('/chat/completions')
async def chat_completions(
        request: Request,
        data: APIChatCompletion,
        login_user: UserPayload = Depends(UserPayload.get_login_user),
):
    start_time = time.time()
    try:
        wsConfig, conversation, message, bishengllm, model_info, is_new_conv = await _initialize_chat(data, login_user)
        conversationId = conversation.chat_id
        conversation_id_for_telemetry = conversationId
    except (BaseErrorCode, ValueError) as e:
        error_response = e if isinstance(e, BaseErrorCode) else ServerError(message=str(e))
        return EventSourceResponse(iter([error_response.to_sse_event_instance()]))
    except Exception as e:
        logger.exception(f'Error in chat completions setup: {e}')
        return EventSourceResponse(iter([ServerError(exception=e).to_sse_event_instance()]))

    def _build_final_content_for_db(final_res, reasoning_res, web_list, web_search_queries):
        if reasoning_res:
            final_res = ''':::thinking\n''' + reasoning_res + '''\n:::''' + final_res
        if web_list:
            web_metadata = _build_web_metadata(data.text, web_list, web_search_queries)
            final_res = ''':::web\n''' + json.dumps(web_metadata, ensure_ascii=False) + '''\n:::''' + final_res
        return final_res

    async def event_stream():
        yield user_message(message.id, conversationId, 'User', data.text)

        prompt = data.text
        web_list = []
        web_search_queries = []
        error = False
        final_res = ''  # Accumulates the final response for the user
        reasoning_res = ''  # Accumulates the reasoning process
        max_token = wsConfig.maxTokens
        runId = uuid4().hex
        index = 0
        stepId = None
        source_document = None
        image_bases64 = []
        try:
            system_content = ''
            if wsConfig.systemPrompt:
                system_content = wsConfig.systemPrompt.format(cur_date=datetime.now().strftime('%Y-%m-%d %H:%M:%S'))

            max_input_tokens = bisheng_settings.get_max_input_tokens()
            context_text = ''
            render_prompt = lambda context: data.text
            daily_tool_calling_enabled = _tool_calling_enabled(wsConfig, data)
            if daily_tool_calling_enabled and not _model_tool_calling_enabled(bishengllm):
                model_name = getattr(bishengllm, 'model_name', None) or data.model
                raise ToolCallingNotEnabledError(
                    msg=f'模型「{model_name}」未开启 Tool calling，不能使用日常模式 Tool Calling'
                )
            # Prepare prompt based on different modes (search, knowledge base, files)
            if data.search_enabled and not daily_tool_calling_enabled:
                stepId = f'step_${uuid4().hex}'
                yield step_message(stepId, runId, index, f'msg_{uuid4().hex}')
                index += 1

                search_decision_prompt = promptSearch % data.text
                searchRes = await bishengllm.ainvoke(search_decision_prompt)

                if _is_web_search_needed(getattr(searchRes, 'content', searchRes)):
                    logger.debug(f'Web search needed for prompt: {data.text}')
                    context_text, web_list, web_search_queries = await _iterative_web_search_context(
                        llm=bishengllm,
                        conversation_id=conversationId,
                        question=data.text,
                        login_user=login_user,
                        override_parent_message_id=data.overrideParentMessageId,
                        response_message_id=data.responseMessageId,
                    )
                    context_text = context_text[:max_token]
                    render_prompt = lambda context: wsConfig.webSearch.prompt.format(
                        search_results=context,
                        cur_date=datetime.now().strftime('%Y-%m-%d'),
                        question=data.text)

            elif not daily_tool_calling_enabled and data.use_knowledge_base and (
                    len(data.use_knowledge_base.personal_knowledge_ids) > 0 or
                    len(data.use_knowledge_base.organization_knowledge_ids) > 0):
                if not stepId:
                    stepId = f'step_${uuid4().hex}'
                    yield step_message(stepId, runId, index, f'msg_{uuid4().hex}')
                    index += 1

                knowledge_progress_queue: asyncio.Queue[str] = asyncio.Queue()

                async def on_knowledge_progress(message: str) -> None:
                    await knowledge_progress_queue.put(message)

                knowledge_task = asyncio.create_task(
                    _iterative_query_knowledge_context(
                        llm=bishengllm,
                        conversation_id=conversationId,
                        question=data.text,
                        use_knowledge_param=data.use_knowledge_base,
                        login_user=login_user,
                        override_parent_message_id=data.overrideParentMessageId,
                        response_message_id=data.responseMessageId,
                        max_input_tokens=max_input_tokens,
                        on_progress=on_knowledge_progress,
                    )
                )
                while not knowledge_task.done() or not knowledge_progress_queue.empty():
                    try:
                        knowledge_progress = knowledge_progress_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        if knowledge_task.done():
                            break
                        try:
                            knowledge_progress = await asyncio.wait_for(
                                knowledge_progress_queue.get(),
                                timeout=0.1,
                            )
                        except asyncio.TimeoutError:
                            continue
                    reasoning_res += knowledge_progress
                    yield SSEResponse(event='on_reasoning_delta',
                                      data=delta(id=stepId, delta={
                                          'content': [{'type': 'think', 'think': knowledge_progress}]})).toString()

                context_str, source_document = await knowledge_task
                context_text = context_str
                if not context_str:
                    render_prompt = lambda context: data.text
                elif wsConfig.knowledgeBase.prompt:
                    render_prompt = lambda context: wsConfig.knowledgeBase.prompt.format(
                        retrieved_file_content=context,
                        question=data.text)
                else:
                    prompt_service = await get_prompt_manager()
                    render_prompt = lambda context: prompt_service.render_prompt(
                        'workstation',
                        'personal_knowledge',
                        retrieved_file_content=context,
                        question=data.text).prompt


            elif data.files:

                logger.info(f'Using file content for prompt.')

                download_tasks = [async_file_download(file.get('filepath')) for file in data.files]

                downloaded_files = await asyncio.gather(*download_tasks)

                visual_tasks = []

                doc_tasks = []

                # image to base64
                async def _read_image_sync(filepath: str, filename: str) -> str:
                    async with aiofiles.open(filepath, mode='rb') as f:
                        image_data = await f.read()
                        ext = filename.split('.')[-1].lower()

                        mime_type = 'jpeg' if ext == 'jpg' else ext

                        return f"data:image/{mime_type};base64," + base64.b64encode(image_data).decode('utf-8')

                for filepath, filename in downloaded_files:

                    file_ext = filename.split('.')[-1].lower()

                    # Determine task type based on file extension and model capabilities
                    if model_info.visual and file_ext in visual_model_file_types:
                        # Image processing task
                        visual_tasks.append(_read_image_sync(filepath=filepath, filename=filename))

                    else:
                        # Document processing task
                        doc_tasks.append(
                            getFileContent(filepath_local=filepath,
                                           file_name=filename,
                                           invoke_user_id=login_user.user_id)
                        )

                # Execute all tasks concurrently
                results = await asyncio.gather(
                    asyncio.gather(*visual_tasks),
                    asyncio.gather(*doc_tasks)
                )

                # results[0] is image base64 list
                # results[1] is document content list
                image_bases64.extend(results[0])
                file_contents = results[1]

                context_text = '\n'.join(file_contents)[:max_token]
                render_prompt = lambda context: wsConfig.fileUpload.prompt.format(
                    file_content=context,
                    question=data.text)

            # Prepare message history before prompt rendering so the current-time prompt
            # is injected only when this conversation has not recorded one yet.
            if data.overrideParentMessageId:
                history_messages = await _get_regenerate_chat_history(
                    conversation_id=conversationId,
                    size=WorkStationService.CHAT_HISTORY_SIZE,
                    override_parent_message_id=data.overrideParentMessageId,
                    response_message_id=data.responseMessageId,
                )
            else:
                history_messages = (
                    await WorkStationService.get_chat_history(
                        conversationId,
                        WorkStationService.CHAT_HISTORY_SIZE,
                    )
                )[:-1]

            previous_web_evidence_context = await _load_previous_web_evidence_context(
                conversation_id=conversationId,
                exclude_message_id=data.responseMessageId,
            )
            if previous_web_evidence_context:
                render_prompt = (
                    lambda context,
                    base_render_prompt=render_prompt,
                    previous_web_evidence_context=previous_web_evidence_context:
                    previous_web_evidence_context + base_render_prompt(context)
                )

            current_time_prompt = ''
            should_append_current_time = is_new_conv and not messages_contain_current_time_prompt(history_messages)
            if should_append_current_time:
                current_time_prompt = build_current_time_system_prompt()
                render_prompt = (
                    lambda context,
                    base_render_prompt=render_prompt,
                    current_time_prompt=current_time_prompt:
                    append_current_time_to_prompt(
                        base_render_prompt(context),
                        current_time_prompt,
                    )
                )

            tool_calling_hint = _tool_calling_prompt_hint(wsConfig, data) if daily_tool_calling_enabled else ''
            if tool_calling_hint:
                render_prompt = (
                    lambda context,
                    base_render_prompt=render_prompt,
                    tool_calling_hint=tool_calling_hint:
                    base_render_prompt(context) + f'\n\n{tool_calling_hint}'
                )

            prompt, final_context_text = _fit_context_prompt(
                llm=bishengllm,
                system_content=system_content,
                user_question=data.text,
                context_text=context_text,
                render_prompt=render_prompt,
                max_input_tokens=max_input_tokens,
            )

            # Update message with the generated prompt if it changed
            if prompt != data.text:
                extra = json.loads(message.extra) if message.extra else {}
                if data.search_enabled:
                    extra['prompt'] = (
                        append_current_time_to_prompt(data.text, current_time_prompt)
                        if current_time_prompt else data.text
                    )
                else:
                    extra['prompt'] = prompt
                message.extra = json.dumps(extra, ensure_ascii=False)
                await ChatMessageDao.ainsert_one(message)
            elif daily_tool_calling_enabled:
                extra = json.loads(message.extra) if message.extra else {}
                extra['prompt'] = (
                    append_current_time_to_prompt(data.text, current_time_prompt)
                    if current_time_prompt else data.text
                )
                extra['tool_calling'] = True
                message.extra = json.dumps(extra, ensure_ascii=False)
                await ChatMessageDao.ainsert_one(message)

            if max_input_tokens > 0:
                history_messages = _fit_history_messages(
                    llm=bishengllm,
                    system_content=system_content,
                    prompt=prompt,
                    history_messages=history_messages,
                    max_input_tokens=max_input_tokens,
                )

            content = [
                {'type': 'text', 'text': prompt},
            ]

            for img_base64 in image_bases64:
                content.append({'type': 'image_url', 'image_url': {
                    'url': img_base64
                }})

            inputs = [*history_messages, HumanMessage(content=content)]
            if system_content:
                inputs.insert(0, SystemMessage(content=system_content))
            _log_workstation_input_stats(
                llm=bishengllm,
                conversation_id=conversationId,
                max_input_tokens=max_input_tokens,
                system_content=system_content,
                user_prompt=data.text,
                context_content=final_context_text,
                history_messages=history_messages,
                final_inputs=inputs,
            )

            if not stepId:
                stepId = 'step_' + uuid4().hex
                yield step_message(stepId, runId, index, f'msg_{uuid4().hex}')
                index += 1

            if daily_tool_calling_enabled:
                tool_web_list = []
                tool_source_document = []
                tool_web_search_queries = []
                final_ai_msg = None

                async for event_type, value in _run_daily_tool_calling(
                    llm=bishengllm,
                    inputs=inputs,
                    data=data,
                    ws_config=wsConfig,
                    login_user=login_user,
                    max_token=max_token,
                    conversation_id=conversationId,
                ):
                    if event_type == 'reasoning':
                        reasoning_res += value
                        yield SSEResponse(event='on_reasoning_delta',
                                          data=delta(id=stepId, delta={
                                              'content': [{'type': 'think', 'think': value}]})).toString()
                    elif event_type == 'text':
                        final_res += value
                        yield SSEResponse(event='on_message_delta',
                                          data=delta(id=stepId,
                                                     delta={'content': [{'type': 'text', 'text': value}]})).toString()
                    elif event_type == 'metadata':
                        tool_web_list, tool_source_document, tool_web_search_queries = value
                    elif event_type == 'final':
                        final_ai_msg = value

                if tool_web_list:
                    web_list.extend(tool_web_list)
                if tool_web_search_queries:
                    for search_query in tool_web_search_queries:
                        if search_query not in web_search_queries:
                            web_search_queries.append(search_query)
                if tool_source_document:
                    source_document = tool_source_document
            else:
                # Stream LLM response
                async for chunk in bishengllm.astream(inputs):
                    content = chunk.content
                    reasoning_content = (
                        chunk.additional_kwargs.get('reasoning_content')
                        or chunk.additional_kwargs.get('reasoning')
                        or ''
                    )
                    if reasoning_content:
                        logger.info('workstation reasoning content: {}', reasoning_content)

                    if content:
                        final_res += content
                        yield SSEResponse(event='on_message_delta',
                                          data=delta(id=stepId,
                                                     delta={'content': [{'type': 'text', 'text': content}]})).toString()
                    if reasoning_content:
                        reasoning_res += reasoning_content
                        yield SSEResponse(event='on_reasoning_delta',
                                          data=delta(id=stepId, delta={
                                              'content': [{'type': 'think', 'think': reasoning_content}]})).toString()

            final_content_for_db = _build_final_content_for_db(final_res, reasoning_res, web_list, web_search_queries)

        except BaseErrorCode as e:
            error = True
            final_content_for_db = json.dumps(e.to_dict())
            yield e.to_sse_event_instance_str()
        except Exception as e:
            error = True
            server_error = ServerError(exception=e)
            logger.exception(f'Error in processing the prompt')
            final_content_for_db = json.dumps(server_error.to_dict())
            yield server_error.to_sse_event_instance_str()

        # Send final message and generate title if needed
        yield await final_message(conversation, conversation.flow_name, message, final_content_for_db,
                                  error, model_info.displayName, source_document)

        if is_new_conv:
            asyncio.create_task(
                genTitle(data.text, final_content_for_db, bishengllm, conversationId, login_user, request))

    try:
        return StreamingResponse(event_stream(), media_type='text/event-stream')
    finally:
        await _log_telemetry_events(login_user.user_id, conversation_id_for_telemetry, start_time)


@router.get('/app/frequently_used')
def frequently_used_chat(login_user: UserPayload = Depends(UserPayload.get_login_user),
                         user_link_type: Optional[str] = 'app',
                         page: Optional[int] = 1,
                         limit: Optional[int] = 8
                         ):
    data, _ = WorkFlowService.get_frequently_used_flows(login_user, user_link_type, page, limit)

    return resp_200(data=data)


@router.post('/app/frequently_used')
def frequently_used_chat(login_user: UserPayload = Depends(UserPayload.get_login_user),
                         data: FrequentlyUsedChat = Body(..., description='Add your favorite apps')
                         ):
    is_new = WorkFlowService.add_frequently_used_flows(login_user, data.user_link_type, data.type_detail)
    if is_new:
        return resp_200(message='Added')
    else:
        return AgentAlreadyExistsError.return_resp()


@router.delete('/app/frequently_used')
def frequently_used_chat(login_user: UserPayload = Depends(UserPayload.get_login_user),
                         user_link_type: Optional[str] = None,
                         type_detail: Optional[str] = None
                         ):
    WorkFlowService.delete_frequently_used_flows(login_user, user_link_type, type_detail)
    return resp_200(message='Delete successful')


@router.get('/app/uncategorized')
def get_uncategorized_chat(login_user: UserPayload = Depends(UserPayload.get_login_user),
                           page: Optional[int] = 1,
                           limit: Optional[int] = 8):
    data, _ = WorkFlowService.get_uncategorized_flows(login_user, page, limit)
    return resp_200(data=data)
