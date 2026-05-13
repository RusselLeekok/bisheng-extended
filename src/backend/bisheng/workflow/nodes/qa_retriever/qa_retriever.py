import json
from typing import Any

from loguru import logger

from bisheng.common.constants.enums.telemetry import ApplicationTypeEnum
from bisheng.interface.initialize.loading import instantiate_vectorstore
from bisheng.interface.vector_store.custom import MilvusWithPermissionCheck
from bisheng.llm.domain import LLMService
from bisheng.llm.domain.const import LLMModelType
from bisheng.llm.domain.models import LLMDao
from bisheng.user.domain.models.user import UserDao
from bisheng.workflow.nodes.base import BaseNode
from bisheng_langchain.chains.retrieval.retrieval_chain import RetrievalChain


class QARetrieverNode(BaseNode):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Initialize input
        self._user_question = self.node_params.get('user_question', '')
        self._qa_knowledge_id = self.node_params.get('qa_knowledge_id', [])
        self._score = self.node_params.get('score', 0.6)
        self._top_k = self._parse_top_k(self.node_params.get('top_k', 1))
        self._advance_kwargs = self.node_params.get('advanced_retrieval_switch', {})
        self._rerank_flag = self._advance_kwargs.get(
            'rerank_flag', self.node_params.get('rerank_flag', False)
        )
        self._rerank_model_id = (
            self._advance_kwargs.get('rerank_model', '')
            or self.node_params.get('rerank_model', '')
        )
        self._rerank_model = None

        # Inisialisasiretriever, Running Initialization
        self._retriever = None

    @staticmethod
    def _parse_top_k(top_k: Any) -> int:
        try:
            top_k = int(top_k)
        except (TypeError, ValueError):
            return 1
        return max(top_k, 1)

    def _init_retriever(self):
        if self._retriever:
            return
        # Vector database client initialization, currently usingMilvus, more rational use of more generic factory methods
        params = {}
        params['search_kwargs'] = {'k': self._top_k, 'score_threshold': self._score}
        params['search_type'] = 'similarity_score_threshold'
        params['collection_name'] = self._qa_knowledge_id  # [{"key":"", "label":""}]
        params['user_name'] = UserDao.get_user(self.user_id).user_name
        params['_is_check_auth'] = False
        knowledge_retriever = instantiate_vectorstore(
            node_type='MilvusWithPermissionCheck',
            class_object=MilvusWithPermissionCheck,
            params=params,
        )

        self._retriever = RetrievalChain(retriever=knowledge_retriever)

    def _init_rerank_model(self):
        if not self._rerank_flag or not self._rerank_model_id:
            return
        if self._rerank_model:
            return
        rerank_model_info = self._resolve_rerank_model_info(self._rerank_model_id)
        if not rerank_model_info:
            logger.warning(
                "workflow_qa_rerank_model_not_found workflow_id={} rerank_model={} skip_rerank=True",
                self.workflow_id,
                self._rerank_model_id,
            )
            return
        if rerank_model_info.model_type != LLMModelType.RERANK.value:
            logger.warning(
                "workflow_qa_rerank_model_type_invalid workflow_id={} rerank_model={} model_type={} skip_rerank=True",
                self.workflow_id,
                self._rerank_model_id,
                rerank_model_info.model_type,
            )
            return
        try:
            self._rerank_model = LLMService.get_bisheng_rerank_sync(model_id=rerank_model_info.id,
                                                                    app_id=self.workflow_id,
                                                                    app_name=self.workflow_name,
                                                                    app_type=ApplicationTypeEnum.WORKFLOW,
                                                                    user_id=self.user_id)
        except Exception:
            logger.exception(
                "workflow_qa_rerank_init_failed workflow_id={} rerank_model={} skip_rerank=True",
                self.workflow_id,
                self._rerank_model_id,
            )

    @staticmethod
    def _resolve_rerank_model_info(model_ref: str):
        model_ref = str(model_ref).strip()
        if not model_ref:
            return None
        if model_ref.isdigit():
            return LLMDao.get_model_by_id(int(model_ref))
        return LLMDao.get_model_by_name_and_type(model_ref, LLMModelType.RERANK)

    def _rerank_documents(self, documents: list, question: str) -> list:
        if not documents:
            return documents
        self._init_rerank_model()
        if not self._rerank_model:
            return documents
        try:
            return list(self._rerank_model.compress_documents(documents, question))
        except Exception:
            logger.exception(
                "workflow_qa_rerank_failed workflow_id={} query={} docs_count={} skip_rerank=True",
                self.workflow_id,
                question[:200],
                len(documents),
            )
            return documents

    @staticmethod
    def _get_document_dedupe_content(document) -> str:
        try:
            answer = json.loads(document.metadata.get('extra', '{}')).get('answer')
            if answer:
                return str(answer)
        except Exception:
            pass
        return getattr(document, 'page_content', '') or ''

    @classmethod
    def _dedupe_documents_by_content(cls, documents: list) -> list:
        deduped = []
        seen = set()
        for document in documents:
            content = cls._get_document_dedupe_content(document)
            fingerprint = ' '.join(content.split())
            if not fingerprint:
                deduped.append(document)
                continue
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            deduped.append(document)
        return deduped

    def _run(self, unique_id: str):
        self._init_retriever()
        question = self.get_other_node_variable(self._user_question)
        result = self._retriever.invoke({'query': question})
        result_documents = self._dedupe_documents_by_content(result['result'])
        result_documents = self._rerank_documents(result_documents, '' if question is None else str(question))
        result_documents = self._dedupe_documents_by_content(result_documents)
        # qa have a result; turn out to bedocument
        if result_documents:
            # the source documents that store the retrieval results,keyLeft and right plus$As source documentkeyGo to inquiry
            self.graph_state.set_variable(self.id, '$retrieved_result$', result_documents[0])
            result_str = '\n\n'.join(
                json.loads(one.metadata['extra'])['answer'] for one in result_documents
            )
        else:
            result_str = ''
            self.graph_state.set_variable(self.id, '$retrieved_result$', None)

        return {
            'retrieved_result': result_str
        }

    def parse_log(self, unique_id: str, result: dict) -> Any:
        return [[
            {
                "key": "user_question",
                "value": self.get_other_node_variable(self._user_question),
                "type": "params"
            },
            {
                "key": "retrieved_result",
                "value": result['retrieved_result'],
                "type": "params"
            }
        ]]
