import asyncio
import json
import re
from datetime import datetime
from typing import Optional, Any

from fastapi import BackgroundTasks, Request
from langchain_core.messages import AIMessage, HumanMessage
from loguru import logger
from openai import BaseModel
from pydantic import field_validator

from bisheng.api.services.base import BaseService
from bisheng.api.services.knowledge import KnowledgeService
from bisheng.api.v1.schema.chat_schema import UseKnowledgeBaseParam
from bisheng.api.v1.schemas import KnowledgeFileOne, KnowledgeFileProcess, WorkstationConfig
from bisheng.common.constants.enums.telemetry import ApplicationTypeEnum
from bisheng.common.dependencies.user_deps import UserPayload
from bisheng.common.errcode.server import EmbeddingModelStatusError
from bisheng.common.models.config import Config, ConfigDao, ConfigKeyEnum
from bisheng.common.services.config_service import settings as bisheng_settings
from bisheng.core.vectorstore.multi_retriever import MultiRetriever
from bisheng.database.constants import MessageCategory
from bisheng.database.models.message import ChatMessage, ChatMessageDao
from bisheng.database.models.role_access import AccessType
from bisheng.database.models.session import MessageSession, MessageSessionDao
from bisheng.database.models.tag import TagDao, TagScopeEnum
from bisheng.knowledge.domain.knowledge_rag import KnowledgeRag
from bisheng.knowledge.domain.models.knowledge import Knowledge, KnowledgeCreate, KnowledgeDao, KnowledgeTypeEnum
from bisheng.llm.domain.const import LLMModelType
from bisheng.llm.domain.models import LLMDao
from bisheng.llm.domain.services import LLMService
from bisheng.tool.domain.langchain.knowledge import KnowledgeRetrieverTool
from bisheng.tool.domain.models.gpts_tools import GptsToolsDao
from bisheng.user.domain.models.user import UserDao


class WorkStationService(BaseService):
    CHAT_HISTORY_SIZE = 20
    TAG_FILTER_PATTERN = re.compile(r'(?<!\S)#([^\s#，,。.!?！？;；:：]+)')

    @staticmethod
    def _normalize_knowledge_ids(values: list[Any] | None) -> list[int]:
        normalized_ids: list[int] = []
        seen_ids: set[int] = set()
        for value in values or []:
            try:
                knowledge_id = int(value)
            except (TypeError, ValueError):
                continue
            if knowledge_id in seen_ids:
                continue
            seen_ids.add(knowledge_id)
            normalized_ids.append(knowledge_id)
        return normalized_ids

    @staticmethod
    async def _resolve_rerank_model(model_ref: str):
        model_ref = str(model_ref).strip()
        if not model_ref:
            return None
        if model_ref.isdigit():
            return await LLMDao.aget_model_by_id(int(model_ref))
        return await LLMDao.aget_model_by_name_and_type(model_ref, LLMModelType.RERANK)

    @classmethod
    def _extract_tag_filters(cls, text: str | None) -> tuple[str, list[str]]:
        if not text:
            return '', []
        names = []
        for match in cls.TAG_FILTER_PATTERN.finditer(text):
            name = match.group(1).strip()
            if name and name not in names:
                names.append(name)
        cleaned_text = cls.TAG_FILTER_PATTERN.sub('', text).strip()
        return cleaned_text, names

    @staticmethod
    def _knowledge_tag_scope(knowledge: Knowledge) -> TagScopeEnum:
        if knowledge.type == KnowledgeTypeEnum.PRIVATE.value:
            return TagScopeEnum.PRIVATE
        return TagScopeEnum.SHARED

    @classmethod
    async def _resolve_tag_filter_file_ids(cls,
                                           knowledge_ids: list[int],
                                           tag_names: list[str],
                                           login_user: UserPayload) -> dict[int, list[int]]:
        if not knowledge_ids or not tag_names:
            return {}
        knowledge_list = await KnowledgeDao.aget_list_by_ids(knowledge_ids)
        knowledge_map = {one.id: one for one in knowledge_list}
        result: dict[int, list[int]] = {}
        for knowledge_id in knowledge_ids:
            knowledge = knowledge_map.get(knowledge_id)
            if not knowledge:
                continue
            if not login_user.access_check(knowledge.user_id, str(knowledge_id), AccessType.KNOWLEDGE):
                continue
            scope = cls._knowledge_tag_scope(knowledge)
            user_id = login_user.user_id if scope == TagScopeEnum.PRIVATE else None
            matched_tags = TagDao.get_knowledge_tags_by_names(knowledge_id, scope, tag_names, user_id)
            if not matched_tags:
                continue
            file_ids = TagDao.get_knowledge_file_ids_by_tags(
                knowledge_id,
                scope,
                [one.id for one in matched_tags],
                user_id,
            )
            if file_ids:
                result[knowledge_id] = file_ids
        return result

    @classmethod
    async def _resolve_tag_filter_file_ids_by_ids(cls,
                                                  knowledge_ids: list[int],
                                                  tag_ids: list[int],
                                                  login_user: UserPayload) -> dict[int, list[int]]:
        if not knowledge_ids or not tag_ids:
            return {}
        knowledge_list = await KnowledgeDao.aget_list_by_ids(knowledge_ids)
        knowledge_map = {one.id: one for one in knowledge_list}
        result: dict[int, list[int]] = {}
        for knowledge_id in knowledge_ids:
            knowledge = knowledge_map.get(knowledge_id)
            if not knowledge:
                continue
            if not login_user.access_check(knowledge.user_id, str(knowledge_id), AccessType.KNOWLEDGE):
                continue
            scope = cls._knowledge_tag_scope(knowledge)
            user_id = login_user.user_id if scope == TagScopeEnum.PRIVATE else None
            file_ids = TagDao.get_knowledge_file_ids_by_tags(
                knowledge_id,
                scope,
                tag_ids,
                user_id,
            )
            if file_ids:
                result[knowledge_id] = file_ids
        return result

    @classmethod
    def update_config(cls, request: Request, login_user: UserPayload, data: WorkstationConfig) \
            -> WorkstationConfig:
        """ Update Workstation Default Configuration """
        config = ConfigDao.get_config(ConfigKeyEnum.WORKSTATION)
        if config:
            config.value = data.model_dump_json()
        else:
            config = Config(key=ConfigKeyEnum.WORKSTATION.value, value=json.dumps(data.dict()))
        ConfigDao.insert_config(config)

        return data

    @classmethod
    def sync_tool_info(cls, tools: list[dict]) -> list[dict]:
        """ Synchronization Tool Information """
        if not tools:
            return []
        tool_type_ids = [t.get("id") for t in tools]
        tool_type_info = GptsToolsDao.get_all_tool_type(tool_type_ids)
        exists_tool_type = {t.id: t for t in tool_type_info}
        tool_info = GptsToolsDao.get_list_by_type(list(exists_tool_type.keys()))
        exists_tool_info = {t.id: t for t in tool_info}
        new_tools = []
        for one in tools:
            new_one = exists_tool_type.get(one.get("id"))
            if not new_one:
                continue
            one["name"] = new_one.name
            one["description"] = new_one.description
            new_children = []
            for item in one.get("children", []):
                if not exists_tool_info.get(item.get("id")):
                    continue
                item["name"] = exists_tool_info[item.get("id")].name
                item["description"] = exists_tool_info[item.get("id")].desc
                item["tool_key"] = exists_tool_info[item.get("id")].tool_key
                new_children.append(item)
            one["children"] = new_children
            new_tools.append(one)
        return new_tools

    @classmethod
    def parse_config(cls, config: Any) -> Optional[WorkstationConfig]:
        if config:
            ret = json.loads(config.value)
            ret = WorkstationConfig(**ret)
            if ret.assistantIcon and ret.assistantIcon.relative_path:
                ret.assistantIcon.image = cls.get_logo_share_link(ret.assistantIcon.relative_path)
            if ret.sidebarIcon and ret.sidebarIcon.relative_path:
                ret.sidebarIcon.image = cls.get_logo_share_link(ret.sidebarIcon.relative_path)

            # Compatible with olderwebsearchConfigure
            if ret.webSearch and not ret.webSearch.params:
                ret.webSearch.tool = 'bing'
                ret.webSearch.params = {'api_key': ret.webSearch.bingKey, 'base_url': ret.webSearch.bingUrl}
            if ret.linsightConfig:
                # Determine if the tool was deleted, Synchronization tool latest information name and description, etc.
                ret.linsightConfig.tools = cls.sync_tool_info(ret.linsightConfig.tools)
            return ret
        return None

    @classmethod
    def get_config(cls) -> WorkstationConfig | None:
        """ Get the default configuration of the workbench """
        config = ConfigDao.get_config(ConfigKeyEnum.WORKSTATION)
        return cls.parse_config(config)

    @classmethod
    async def aget_config(cls) -> WorkstationConfig | None:
        """ Get the default configuration of the workbench asynchronously """
        config = await ConfigDao.aget_config(ConfigKeyEnum.WORKSTATION)
        return cls.parse_config(config)

    @classmethod
    def uploadPersonalKnowledge(
            cls,
            request: Request,
            login_user: UserPayload,
            file_path,
            background_tasks: BackgroundTasks,
    ):
        # Check if there is a personal knowledge base
        knowledge = KnowledgeDao.get_user_knowledge(login_user.user_id, None,
                                                    KnowledgeTypeEnum.PRIVATE)
        if not knowledge:
            model = LLMService.get_knowledge_llm()
            knowledgeCreate = KnowledgeCreate(name='Personal Knowledge Base',
                                              type=KnowledgeTypeEnum.PRIVATE.value,
                                              user_id=login_user.user_id,
                                              model=model.embedding_model_id)

            knowledge = KnowledgeService.create_knowledge(request, login_user, knowledgeCreate)
        else:
            knowledge = knowledge[0]
        req_data = KnowledgeFileProcess(knowledge_id=knowledge.id,
                                        file_list=[KnowledgeFileOne(file_path=file_path)])
        try:
            _ = LLMService.get_bisheng_knowledge_embedding(login_user.user_id, int(knowledge.model))
        except Exception as e:
            raise EmbeddingModelStatusError(exception=e)
        res = KnowledgeService.process_knowledge_file(request,
                                                      login_user,
                                                      background_tasks, req_data)
        return res

    @classmethod
    def queryKnowledgeList(
            cls,
            request: Request,
            login_user: UserPayload,
            page: int,
            size: int,
    ):
        # Check if there is a personal knowledge base
        knowledge = KnowledgeDao.get_user_knowledge(login_user.user_id, None,
                                                    KnowledgeTypeEnum.PRIVATE)
        if not knowledge:
            return [], 0
        res, total, _ = KnowledgeService.get_knowledge_files(
            request,
            login_user,
            knowledge[0].id,
            page=page,
            page_size=size)
        return res, total

    @classmethod
    async def queryChunksFromDB(cls, question: str, use_knowledge_param: UseKnowledgeBaseParam,
                                max_token: int,
                                login_user: UserPayload,
                                original_question: str | None = None) -> tuple[list[Any], None] | tuple[list[Any], Any]:
        """
        Query relevant knowledge blocks from the database
        
        Args:
            max_token: MaxtokenLimit
            question: User Query Questions
            use_knowledge_param: Working with Knowledge Base Parameters
            login_user: Logged in user information
            
        Returns:
            List[str]: Formatted Knowledge Base Content List in the following format:
                "[file name]:The file name\n[file content begin]\nContents\n[file content end]\n"
        """
        knowledge_vector_list = {}
        try:
            query = question.strip() if isinstance(question, str) else ""
            selected_tag_ids = cls._normalize_knowledge_ids(
                getattr(use_knowledge_param, "selected_tag_ids", [])
            )
            tag_names: list[str] = []
            if not selected_tag_ids:
                cleaned_query, _ = cls._extract_tag_filters(query)
                _, tag_names = cls._extract_tag_filters(original_question or query)
                if tag_names and cleaned_query:
                    query = cleaned_query

            knowledge_ids = []

            organization_knowledge_ids = cls._normalize_knowledge_ids(
                use_knowledge_param.organization_knowledge_ids
            )
            personal_knowledge_ids = cls._normalize_knowledge_ids(
                use_knowledge_param.personal_knowledge_ids
            )

            if organization_knowledge_ids:
                # Call the Knowledge Base service to get the Knowledge Block if there is an Organizational Knowledge Base
                knowledge_ids.extend(organization_knowledge_ids)

            if personal_knowledge_ids:
                personal_knowledge = await KnowledgeDao.aget_user_knowledge(login_user.user_id,
                                                                            knowledge_type=KnowledgeTypeEnum.PRIVATE)
                if personal_knowledge:
                    user_personal_ids = {one.id for one in personal_knowledge}
                    knowledge_ids.extend([
                        knowledge_id for knowledge_id in personal_knowledge_ids
                        if knowledge_id in user_personal_ids
                    ])

            knowledge_ids = cls._normalize_knowledge_ids(knowledge_ids)
            tag_filter_file_ids: dict[int, list[int]] = {}
            if selected_tag_ids:
                tag_filter_file_ids = await cls._resolve_tag_filter_file_ids_by_ids(
                    knowledge_ids,
                    selected_tag_ids,
                    login_user,
                )
                knowledge_ids = [
                    knowledge_id for knowledge_id in knowledge_ids
                    if tag_filter_file_ids.get(knowledge_id)
                ]
                if not knowledge_ids:
                    return [], None
            elif tag_names:
                tag_filter_file_ids = await cls._resolve_tag_filter_file_ids(
                    knowledge_ids,
                    tag_names,
                    login_user,
                )
                knowledge_ids = [
                    knowledge_id for knowledge_id in knowledge_ids
                    if tag_filter_file_ids.get(knowledge_id)
                ]
                if not knowledge_ids:
                    return [], None

            knowledge_vector_list = await KnowledgeRag.get_multi_knowledge_vectorstore(
                invoke_user_id=login_user.user_id,
                knowledge_ids=knowledge_ids,
                user_name=login_user.user_name)

            all_milvus, all_milvus_filter = [], []
            all_es, all_es_filter = [], []
            multi_milvus_retriever, multi_es_retriever = None, None
            retrieval_conf = bisheng_settings.get_knowledge().retrieval
            for knowledge_id, vectorstore_info in knowledge_vector_list.items():
                milvus_vectorstore = vectorstore_info.get("milvus")
                es_vectorstore = vectorstore_info.get("es")
                if milvus_vectorstore:
                    milvus_kwargs = {
                        "k": retrieval_conf.vector_search.result_count,
                        "param": {"ef": retrieval_conf.vector_search.candidate_count}
                    }
                    if tag_filter_file_ids:
                        milvus_kwargs["expr"] = f"document_id in {tag_filter_file_ids.get(knowledge_id, [])}"
                    all_milvus.append(milvus_vectorstore)
                    all_milvus_filter.append(milvus_kwargs)
                if es_vectorstore:
                    es_kwargs = {"k": retrieval_conf.keyword_search.result_count}
                    if tag_filter_file_ids:
                        es_kwargs["filter"] = [{
                            "terms": {"metadata.document_id": tag_filter_file_ids.get(knowledge_id, [])}
                        }]
                    all_es.append(es_vectorstore)
                    all_es_filter.append(es_kwargs)
            if all_milvus:
                multi_milvus_retriever = MultiRetriever(
                    vectors=all_milvus,
                    search_kwargs=all_milvus_filter,
                    finally_k=retrieval_conf.merged_result_count
                )
            if all_es:
                multi_es_retriever = MultiRetriever(
                    vectors=all_es,
                    search_kwargs=all_es_filter,
                    finally_k=retrieval_conf.merged_result_count
                )
            rerank = None
            if retrieval_conf.rerank_enabled and retrieval_conf.rerank_model:
                rerank_model_info = await cls._resolve_rerank_model(retrieval_conf.rerank_model)
                if rerank_model_info:
                    try:
                        rerank = await LLMService.get_bisheng_rerank(
                            model_id=rerank_model_info.id,
                            app_id=ApplicationTypeEnum.DAILY_CHAT.value,
                            app_name=ApplicationTypeEnum.DAILY_CHAT.value,
                            app_type=ApplicationTypeEnum.DAILY_CHAT,
                            user_id=login_user.user_id,
                        )
                        logger.info(
                            "knowledge_retrieval_rerank_enabled rerank_model={}",
                            retrieval_conf.rerank_model,
                        )
                    except Exception:
                        logger.exception(
                            "knowledge_retrieval_rerank_init_failed rerank_model={} skip_rerank=True",
                            retrieval_conf.rerank_model,
                        )
                else:
                    logger.warning(
                        "knowledge_retrieval_rerank_model_not_found rerank_model={} skip_rerank=True",
                        retrieval_conf.rerank_model,
                    )
            tool_kwargs = retrieval_conf.as_tool_kwargs()
            tool_kwargs["max_content"] = (
                min(max_token, retrieval_conf.max_content)
                if max_token > 0 else retrieval_conf.max_content
            )
            knowledge_retriever_tool = KnowledgeRetrieverTool(
                vector_retriever=multi_milvus_retriever,
                elastic_retriever=multi_es_retriever,
                rerank=rerank,
                **tool_kwargs,
            )

            finally_docs = await knowledge_retriever_tool.ainvoke({"query": query})

            # Format the retrieval results to the specified template format
            formatted_results = []
            if finally_docs:
                for doc in finally_docs:
                    # Get the filename, preferably from metadata Get in
                    file_name = doc.metadata.get('source') or doc.metadata.get('document_name')
                    # Get document content
                    content = doc.page_content.strip()

                    # Organize content in template format
                    formatted_content = f"[file name]:{file_name}\n[file content begin]\n{content}\n[file content end]\n"
                    formatted_results.append(formatted_content)

            return formatted_results, finally_docs
        except Exception as e:
            logger.error(f"queryChunksFromDB error: {e}")
            return [], None
        finally:
            await cls._close_knowledge_vectorstores(knowledge_vector_list)

    @staticmethod
    async def _close_knowledge_vectorstores(knowledge_vector_list: dict):
        for vectorstore_info in (knowledge_vector_list or {}).values():
            if not isinstance(vectorstore_info, dict):
                continue
            for vectorstore_key in ("milvus", "es"):
                vectorstore = vectorstore_info.get(vectorstore_key)
                if not vectorstore:
                    continue
                close_method = getattr(vectorstore, "aclose", None) or getattr(vectorstore, "close", None)
                if not close_method:
                    continue
                try:
                    result = close_method()
                    if hasattr(result, "__await__"):
                        await result
                except Exception:
                    logger.debug(
                        "knowledge_vectorstore_close_failed vectorstore_key={} vectorstore_type={}",
                        vectorstore_key,
                        vectorstore.__class__.__name__,
                    )

    @classmethod
    async def get_chat_history(cls, chat_id: str, size: int = CHAT_HISTORY_SIZE):
        chat_history = []
        messages = await ChatMessageDao.aget_messages_by_chat_id(
            chat_id,
            ['question', 'answer'],
            size,
            newest_first=True,
        )
        messages = list(reversed(messages))
        for one in messages:
            # bug fix When constructing multi-turn dialogues, the input and response of
            # the user and the assistant were reversed, leading to incorrect question-and-answer sequences.
            extra = json.loads(one.extra) or {}
            content = extra['prompt'] if 'prompt' in extra else one.message
            if one.category == MessageCategory.QUESTION.value:
                if cls.contains_web_search_context(content):
                    content = one.message
                chat_history.append(HumanMessage(content=content))
            elif one.category == MessageCategory.ANSWER.value:
                chat_history.append(AIMessage(content=cls.strip_answer_metadata_context(content)))
        logger.info(
            'loaded {} chat history for chat_id {}',
            len(chat_history),
            chat_id,
        )
        return chat_history

    @staticmethod
    def strip_answer_metadata_context(content: str | None) -> str:
        content = content or ''
        metadata_markers = (':::web\n', ':::thinking\n')
        while content.startswith(metadata_markers):
            end_index = content.find('\n:::', min(len(marker) for marker in metadata_markers))
            if end_index < 0:
                return content
            content = content[end_index + len('\n:::'):]
        return content

    @staticmethod
    def strip_web_search_context(content: str | None) -> str:
        return WorkStationService.strip_answer_metadata_context(content)

    @staticmethod
    def contains_web_search_context(content: str | None) -> bool:
        return bool(content and '[webpage $' in content)


class WorkstationMessage(BaseModel):
    messageId: str
    conversationId: str
    createdAt: datetime
    isCreatedByUser: bool
    model: Optional[str]
    parentMessageId: Optional[str]
    user_name: Optional[str]
    sender: str
    text: str
    updateAt: datetime
    files: Optional[list]
    error: Optional[bool] = False
    unfinished: Optional[bool] = False
    flow_name: Optional[str] = None
    source: Optional[int] = None

    @field_validator('messageId', mode='before')
    @classmethod
    def convert_message_id(cls, value: Any) -> str:
        if isinstance(value, str):
            return value
        return str(value)

    @field_validator('parentMessageId', mode='before')
    @classmethod
    def convert_parent_message_id(cls, value: Any) -> str:
        if isinstance(value, str):
            return value
        return str(value)

    @classmethod
    async def from_chat_message(cls, message: ChatMessage):
        files = json.loads(message.files) if message.files else []
        user_model = await UserDao.aget_user(message.user_id)
        message_session_model = await MessageSessionDao.async_get_one(chat_id=message.chat_id)
        return cls(
            messageId=str(message.id),
            conversationId=message.chat_id,
            createdAt=message.create_time,
            updateAt=message.update_time,
            isCreatedByUser=not message.is_bot,
            model=None,
            parentMessageId=json.loads(message.extra).get('parentMessageId'),
            error=json.loads(message.extra).get('error', False),
            unfinished=json.loads(message.extra).get('unfinished', False),
            user_name=user_model.user_name,
            sender=message.sender,
            text=message.message,
            files=files,
            flow_name=message_session_model.flow_name if message_session_model else None,
            source=message.source
        )


class WorkstationConversation(BaseModel):
    conversationId: str
    user: str
    createdAt: datetime
    updateAt: datetime
    model: Optional[str]
    title: Optional[str]

    @classmethod
    def from_chat_session(cls, session: MessageSession):
        return cls(
            conversationId=session.chat_id,
            user=str(session.user_id),
            createdAt=session.create_time,
            updateAt=session.update_time,
            model=None,
            title=session.flow_name,
        )

    @field_validator('user', mode='before')
    @classmethod
    def convert_user(cls, v: Any) -> str:
        if isinstance(v, str):
            return v
        return str(v)


class SSECallbackClient:

    def __init__(self):
        self.queue = asyncio.Queue()

    async def send_json(self, data):
        self.queue.put_nowait(data)
