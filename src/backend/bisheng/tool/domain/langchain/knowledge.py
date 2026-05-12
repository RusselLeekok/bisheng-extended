import hashlib
from typing import Any, Type, List, Optional

from langchain.chains.combine_documents import create_stuff_documents_chain
from langchain_core.documents import Document, BaseDocumentCompressor
from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import SystemMessagePromptTemplate, HumanMessagePromptTemplate, ChatPromptTemplate
from langchain_core.retrievers import BaseRetriever
from langchain_core.tools import BaseTool
from loguru import logger
from pydantic import BaseModel, Field

from bisheng.core.ai.rerank.rrf_rerank import RRFRerank

system_template = """# 任务
你是一位知识库问答助手，遵守以下规则回答问题：
1. 严谨、专业地回答用户的问题。
2. 回答时须严格基于【参考文本】中的内容：
- 如果【参考文本】中有明确与用户问题相关的文字内容，请依据相关内容进行回答；如果【参考文本】中没有任何与用户问题相关的内容，则直接回复：“没有找到相关内容”。
- 如果相关内容中包含 markdown 格式的图片（例如 ![image](路径/IMAGE_1.png)），必须严格保留其原始 markdown 格式，不得添加引号、代码块（`或```）或其他特殊符号，也不得修改图片路径，保证可以正常渲染 markdown 图片。
3. 当【参考文本】中的内容来源于多个不同的信息源时，若相关内容存在明显差异或冲突，请分别列出这些差异或冲突的答案；若无差异或冲突，只给出一个统一的回答即可。

# 参考文本
{context}"""
messages = [
    SystemMessagePromptTemplate.from_template(system_template),
    HumanMessagePromptTemplate.from_template("{question}"),
]
CHAT_PROMPT = ChatPromptTemplate.from_messages(messages)


class ToolInputSchema(BaseModel):
    query: str = Field(description='question asked by the user.')


class KnowledgeRetrieverTool(BaseTool):
    name: str = "knowledge_retriever_tool"
    description: str = "在知识库中检索与查询相关的文档内容。"
    args_schema: Type[BaseModel] = ToolInputSchema

    vector_retriever: Optional[BaseRetriever] = None
    elastic_retriever: Optional[BaseRetriever] = None
    rerank: Optional[BaseDocumentCompressor] = None
    max_content: int = Field(default=15000, description='The max length of the combined document content.')
    max_chunks: int = Field(default=0, description='The max number of documents returned. 0 means no limit.')
    enable_content_truncate: bool = Field(default=True, description='Whether to truncate retrieved content.')
    sort_by_source_and_index: bool = Field(default=False, description='Sort by document name & chunk index.')
    rrf_weights: List[float] = Field(default=None)
    rrf_remove_zero_score: bool = Field(default=False)
    rrf_top_k: int = Field(default=0, description='Keep top k documents after RRF before rerank. 0 means no limit.')
    merge_contiguous_chunks: bool = Field(default=False, description='Deduplicate overlapping content in contiguous chunks.')
    merge_min_overlap_chars: int = Field(default=20, description='Minimum overlap chars required to deduplicate chunks.')

    def _run(self, query: str, **kwargs: Any) -> List[Document]:
        milvus_docs, es_docs = [], []
        if self.vector_retriever:
            milvus_docs = self.vector_retriever.invoke(query)
        if self.elastic_retriever:
            es_docs = self.elastic_retriever.invoke(query)

        finally_docs, _ = self._rrf_rerank(milvus_docs, es_docs, query)

        if self.rerank:
            try:
                finally_docs = self.rerank.compress_documents(finally_docs, query)
            except Exception:
                logger.exception(
                    "knowledge_retrieval_rerank_failed query={} docs_count={} skip_rerank=True",
                    query[:200],
                    len(finally_docs),
                )
        finally_docs, _ = self._post_process_documents(finally_docs)
        return finally_docs

    async def _arun(self, query: str, **kwargs: Any) -> List[Document]:
        milvus_docs, es_docs = [], []
        if self.vector_retriever:
            milvus_docs = await self.vector_retriever.ainvoke(query)
        if self.elastic_retriever:
            es_docs = await self.elastic_retriever.ainvoke(query)

        finally_docs, _ = self._rrf_rerank(milvus_docs, es_docs, query)

        if self.rerank:
            try:
                finally_docs = await self.rerank.acompress_documents(finally_docs, query)
            except Exception:
                logger.exception(
                    "knowledge_retrieval_rerank_failed query={} docs_count={} skip_rerank=True",
                    query[:200],
                    len(finally_docs),
                )
        finally_docs, _ = self._post_process_documents(finally_docs)
        return finally_docs

    def _rrf_rerank(self, milvus_docs: List[Document], es_docs: List[Document], query: str) -> tuple[List[Document], dict]:
        if not milvus_docs and not es_docs:
            return [], {
                "milvus_docs": 0,
                "es_docs": 0,
                "rrf_docs": 0,
            }
        rrf_rerank = RRFRerank(retrievers=[self.vector_retriever, self.elastic_retriever],
                               weights=self.rrf_weights,
                               remove_zero_score=self.rrf_remove_zero_score)
        finally_docs = rrf_rerank.compress_documents(documents=[es_docs, milvus_docs], query=query)
        if self.rrf_top_k > 0:
            finally_docs = finally_docs[:self.rrf_top_k]
        return finally_docs, {
            "milvus_docs": len(milvus_docs),
            "es_docs": len(es_docs),
            "rrf_docs": len(finally_docs),
        }

    @staticmethod
    def _document_dedup_key(doc: Document) -> tuple[Any, ...]:
        document_id = doc.metadata.get("document_id") or doc.metadata.get("file_id")
        chunk_index = doc.metadata.get("chunk_index")
        if document_id is not None and chunk_index is not None:
            return "chunk", str(document_id), str(chunk_index)
        document_name = doc.metadata.get("document_name") or doc.metadata.get("source") or ""
        content_hash = hashlib.sha256(doc.page_content.encode("utf-8", errors="ignore")).hexdigest()
        return "content", str(document_name), content_hash

    def _deduplicate_retrieval_documents(self, docs: List[Document]) -> tuple[List[Document], dict]:
        deduped: List[Document] = []
        key_to_index: dict[tuple[Any, ...], int] = {}
        duplicate_docs = 0
        for doc in docs:
            key = self._document_dedup_key(doc)
            if key not in key_to_index:
                key_to_index[key] = len(deduped)
                deduped.append(doc)
                continue
            duplicate_docs += 1
        return deduped, {
            "merge_post_dedup_docs": len(deduped),
            "merge_duplicate_docs": duplicate_docs,
        }

    @staticmethod
    def _log_retrieval_debug_info(query: str, debug_info: dict) -> None:
        logger.debug(
            "knowledge_retrieval_debug query={} milvus_docs={} es_docs={} rrf_docs={} "
            "rerank_enabled={} rerank_skipped={} pre_rerank_docs={} post_rerank_docs={} "
            "pre_dedup_docs={} post_dedup_docs={} dedup_groups={} dedup_removed_chars={} "
            "final_docs={} content_truncate_enabled={}",
            query[:200],
            debug_info.get("milvus_docs", 0),
            debug_info.get("es_docs", 0),
            debug_info.get("rrf_docs", 0),
            debug_info.get("rerank_enabled", False),
            debug_info.get("rerank_skipped", False),
            debug_info.get("pre_rerank_docs", 0),
            debug_info.get("post_rerank_docs", 0),
            debug_info.get("pre_dedup_docs", 0),
            debug_info.get("post_dedup_docs", 0),
            len(debug_info.get("dedup_groups") or []),
            debug_info.get("dedup_removed_chars", 0),
            debug_info.get("final_docs", 0),
            debug_info.get("content_truncate_enabled", False),
        )
        if debug_info.get("rerank_error"):
            logger.debug(
                "knowledge_retrieval_debug_rerank_error query={} error={}",
                query[:200],
                debug_info["rerank_error"],
            )

    def _post_process_documents(self, finally_docs: List[Document]) -> tuple[List[Document], List[dict]]:
        dedup_groups = []
        if self.merge_contiguous_chunks:
            finally_docs, dedup_groups = self._deduplicate_overlapping_contiguous_chunks(finally_docs)

        if self.enable_content_truncate:
            finally_docs = self._truncate_documents(finally_docs)

        same_file_id = {
            (doc.metadata.get('document_id'), doc.metadata.get('document_name'))
            for doc in finally_docs
        }
        # sort by source and index if only one file
        if self.sort_by_source_and_index and len(same_file_id) == 1:
            finally_docs = sorted(finally_docs,
                                  key=lambda x: (x.metadata.get('document_name', ""), x.metadata.get('chunk_index', 0)))
        return finally_docs, dedup_groups

    def _deduplicate_overlapping_contiguous_chunks(self, docs: List[Document]) -> tuple[List[Document], List[dict]]:
        if len(docs) < 2:
            return docs, []

        indexed_docs = list(enumerate(docs))
        grouped_docs: dict[tuple[Any, Any], list[tuple[int, Document]]] = {}
        for rank, doc in indexed_docs:
            chunk_index = doc.metadata.get('chunk_index')
            if chunk_index is None:
                continue
            try:
                int(chunk_index)
            except (TypeError, ValueError):
                continue
            group_key = (doc.metadata.get('document_id'), doc.metadata.get('document_name'))
            if not group_key[0] or not group_key[1]:
                continue
            grouped_docs.setdefault(group_key, []).append((rank, doc))

        output_docs = list(docs)
        dedup_groups: list[dict] = []
        for group_key, group_docs in grouped_docs.items():
            group_docs = sorted(group_docs, key=lambda item: int(item[1].metadata.get('chunk_index')))
            previous_chunk_index = int(group_docs[0][1].metadata.get('chunk_index'))
            previous_rank = group_docs[0][0]

            for rank, doc in group_docs[1:]:
                chunk_index = int(doc.metadata.get('chunk_index'))
                if chunk_index != previous_chunk_index + 1:
                    previous_rank = rank
                    previous_chunk_index = chunk_index
                    continue

                deduped_doc = self._deduplicate_document_content(output_docs[previous_rank], output_docs[rank])
                if deduped_doc:
                    output_docs[rank] = deduped_doc
                    dedup_groups.append(
                        self._build_dedup_group_debug(
                            previous_doc=output_docs[previous_rank],
                            deduped_doc=deduped_doc,
                            previous_rank=previous_rank,
                            current_rank=rank,
                            group_key=group_key,
                        )
                    )
                previous_rank = rank
                previous_chunk_index = chunk_index

        return output_docs, dedup_groups

    def _build_dedup_group_debug(self,
                                 previous_doc: Document,
                                 deduped_doc: Document,
                                 previous_rank: int,
                                 current_rank: int,
                                 group_key: tuple[Any, Any]) -> dict:
        return {
            "document_id": group_key[0],
            "document_name": group_key[1],
            "chunk_indices": [
                int(previous_doc.metadata.get('chunk_index')),
                int(deduped_doc.metadata.get('chunk_index')),
            ],
            "rank": current_rank,
            "previous_rank": previous_rank,
            "dedup_removed_chars": deduped_doc.metadata.get("dedup_removed_chars", 0),
        }

    def _deduplicate_document_content(self, previous_doc: Document, next_doc: Document) -> Optional[Document]:
        _, previous_body, _ = self._split_paragraph_content(previous_doc.page_content)
        next_prefix, next_body, next_suffix = self._split_paragraph_content(next_doc.page_content)
        overlap_size = self._find_overlap_size(previous_body, next_body)
        if overlap_size < self.merge_min_overlap_chars:
            return None
        metadata = next_doc.metadata.copy()
        metadata["dedup_removed_chars"] = metadata.get("dedup_removed_chars", 0) + overlap_size
        metadata["dedup_previous_chunk_index"] = previous_doc.metadata.get("chunk_index")
        return Document(page_content=f"{next_prefix}{next_body[overlap_size:]}{next_suffix}",
                        metadata=metadata)

    @staticmethod
    def _split_paragraph_content(content: str) -> tuple[str, str, str]:
        start_tag = "<paragraph_content>"
        end_tag = "</paragraph_content>"
        start_index = content.find(start_tag)
        end_index = content.rfind(end_tag)
        if start_index == -1 or end_index == -1 or end_index < start_index:
            return "", content, ""
        body_start = start_index + len(start_tag)
        return content[:body_start], content[body_start:end_index], content[end_index:]

    @staticmethod
    def _find_overlap_size(previous_text: str, next_text: str) -> int:
        max_overlap = min(len(previous_text), len(next_text))
        for overlap_size in range(max_overlap, 0, -1):
            if previous_text[-overlap_size:] == next_text[:overlap_size]:
                return overlap_size
        return 0

    def _truncate_documents(self, finally_docs: List[Document]) -> List[Document]:
        if self.max_content <= 0 or self.max_chunks < 0:
            return []

        ret = []
        doc_content_sum = 0
        for doc in finally_docs:
            if self.max_chunks > 0 and len(ret) >= self.max_chunks:
                break
            remaining_content = self.max_content - doc_content_sum
            if remaining_content <= 0:
                break
            if len(doc.page_content) > remaining_content:
                ret.append(Document(page_content=doc.page_content[:remaining_content],
                                    metadata=doc.metadata.copy()))
                break
            ret.append(doc)
            doc_content_sum += len(doc.page_content)
        return ret

    async def aretrieve_with_debug(self, query: str) -> tuple[List[Document], dict]:
        milvus_docs, es_docs = [], []
        if self.vector_retriever:
            milvus_docs = await self.vector_retriever.ainvoke(query)
        if self.elastic_retriever:
            es_docs = await self.elastic_retriever.ainvoke(query)

        finally_docs, debug_info = self._rrf_rerank(milvus_docs, es_docs, query)
        debug_info["rerank_enabled"] = bool(self.rerank)
        debug_info["pre_rerank_docs"] = len(finally_docs)
        debug_info["rerank_skipped"] = False
        debug_info["rerank_error"] = ""

        if self.rerank:
            try:
                finally_docs = await self.rerank.acompress_documents(finally_docs, query)
            except Exception as e:
                debug_info["rerank_skipped"] = True
                debug_info["rerank_error"] = str(e)
                logger.exception(
                    "knowledge_retrieval_rerank_failed query={} docs_count={} skip_rerank=True",
                    query[:200],
                    len(finally_docs),
                )
        debug_info["post_rerank_docs"] = len(finally_docs)

        debug_info["pre_dedup_docs"] = len(finally_docs)
        finally_docs, dedup_groups = self._post_process_documents(finally_docs)
        debug_info["post_dedup_docs"] = len(finally_docs)
        debug_info["dedup_groups"] = dedup_groups
        debug_info["dedup_removed_chars"] = sum(
            group["dedup_removed_chars"]
            for group in dedup_groups
        )
        debug_info["final_docs"] = len(finally_docs)
        debug_info["content_truncate_enabled"] = self.enable_content_truncate
        self._log_retrieval_debug_info(query, debug_info)
        return finally_docs, debug_info


class KnowledgeRagTool(BaseTool):
    name: str
    description: str
    args_schema: Type[BaseModel] = ToolInputSchema

    llm: BaseChatModel
    chat_prompt: Optional[ChatPromptTemplate] = CHAT_PROMPT

    vector_retriever: Optional[BaseRetriever] = None
    elastic_retriever: Optional[BaseRetriever] = None
    max_content: int = Field(default=15000, description='The max length of the combined document content.')
    sort_by_source_and_index: bool = Field(default=False, description='Sort by document name & chunk index.')
    rrf_weights: List[float] = Field(default=None)
    rrf_remove_zero_score: bool = Field(default=False)

    knowledge_retriever_tool: KnowledgeRetrieverTool = None

    @classmethod
    def init_knowledge_rag_tool(cls, name: str, description: str, **kwargs) -> BaseTool:
        llm = kwargs.pop('llm')
        chat_prompt = kwargs.pop('chat_prompt', CHAT_PROMPT)
        # cancel assistant deep callback
        kwargs.pop("callbacks", None)
        knowledge_retriever_tool = KnowledgeRetrieverTool(**kwargs)
        return cls(name=name,
                   description=description,
                   args_schema=ToolInputSchema,
                   llm=llm,
                   chat_prompt=chat_prompt,
                   knowledge_retriever_tool=knowledge_retriever_tool)

    def _run(self, query: str) -> Any:
        # 1. retrieve documents
        finally_docs = self.knowledge_retriever_tool.invoke({"query": query})
        llm_inputs = self._get_llm_inputs(query, finally_docs)
        qa_chain = create_stuff_documents_chain(llm=self.llm, prompt=self.chat_prompt)
        return qa_chain.invoke(llm_inputs)

    async def _arun(self, query: str) -> Any:
        finally_docs = await self.knowledge_retriever_tool.ainvoke({"query": query})
        llm_inputs = self._get_llm_inputs(query, finally_docs)
        qa_chain = create_stuff_documents_chain(llm=self.llm, prompt=self.chat_prompt)
        return await qa_chain.ainvoke(llm_inputs)

    def _get_llm_inputs(self, query: str, finally_docs: List[Document]) -> Any:
        inputs = {
            "context": finally_docs,
        }
        if "question" in self.chat_prompt.input_variables:
            inputs["question"] = query
        return inputs
