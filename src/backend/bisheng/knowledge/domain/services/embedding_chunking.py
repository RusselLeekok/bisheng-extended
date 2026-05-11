import copy
import re
import time
from typing import Iterable, List, Optional, Tuple

from langchain.schema.document import Document
from langchain_core.embeddings import Embeddings
from loguru import logger


class EmbeddingChunkingError(Exception):
    pass


class EmbeddingChunkingStrategy:

    def __init__(
        self,
        embeddings: Embeddings,
        min_chunk_size: int = 100,
        max_chunk_size: int = 1200,
        similarity_threshold: float = 0.65,
        chunk_overlap: int = 80,
        embedding_batch_size: int = 100,
    ):
        self.embeddings = embeddings
        self.min_chunk_size = min_chunk_size
        self.max_chunk_size = max_chunk_size
        self.similarity_threshold = similarity_threshold
        self.chunk_overlap = chunk_overlap
        self.embedding_batch_size = embedding_batch_size
        self._sentence_splitter = None

    def _get_sentence_splitter(self):
        if self._sentence_splitter is not None:
            return self._sentence_splitter
        try:
            import hanlp
            self._sentence_splitter = hanlp.load(hanlp.pretrained.eos.UD_CTB_EOS_MUL)
            logger.info("knowledge_sentence_splitter=hanlp model=UD_CTB_EOS_MUL")
        except Exception as exc:
            logger.warning("hanlp_load_failed fallback=regex error={}", exc)
            self._sentence_splitter = False
        return self._sentence_splitter

    def split_documents(self, documents: Iterable[Document]) -> List[Document]:
        result: List[Document] = []
        t0 = time.time()
        for doc in documents:
            result.extend(self._split_one_document(doc))
        if not result:
            raise EmbeddingChunkingError("embedding chunking returned no chunks")
        logger.info(
            "embedding_chunking_complete chunks={} timecost={:.1f}s",
            len(result), time.time() - t0,
        )
        return result

    async def async_split_documents(self, documents: Iterable[Document]) -> List[Document]:
        import asyncio
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self.split_documents, documents)

    def _split_one_document(self, doc: Document) -> List[Document]:
        source_text = doc.page_content
        if not source_text or not source_text.strip():
            return []

        sentences = self._split_sentences(source_text)
        if len(sentences) < 2:
            return self._single_sentence_document(doc, sentences)

        # Pack consecutive table sentences into super-sentences
        sentences = self._pack_table_sentences(sentences)

        sentence_texts = [s[0] for s in sentences]
        embeddings = self._compute_embeddings(sentence_texts)

        similarities = []
        for i in range(len(embeddings) - 1):
            sim = self._similarity(embeddings[i], embeddings[i + 1])
            similarities.append(sim)

        groups = self._merge_sentences(sentences, similarities)
        documents = self._create_documents(doc, groups)
        return self._add_overlap_context(documents)

    @staticmethod
    def _pack_table_sentences(
        sentences: List[Tuple[str, int, int]],
    ) -> List[Tuple[str, int, int]]:
        """Pack consecutive Markdown table sentences into super-sentences.

        Detects adjacent sentences that form a Markdown table (rows starting/ending
        with ``|`` and a distinctive ``|---|---|`` separator), then merges them into
        a single unit.  The packed super-sentence is treated as an atomic block in
        subsequent similarity computation and merging, preserving table integrity.
        """
        if len(sentences) < 3:
            return sentences

        # Classify each sentence
        is_table_row = []
        has_separator = [False] * len(sentences)
        for i, (text, _, _) in enumerate(sentences):
            stripped = text.strip()
            if re.match(r'^\|[\s:]*-{3,}[\s:]*\|$', stripped):
                has_separator[i] = True
                is_table_row.append(True)
            elif re.match(r'^\|.+\|$', stripped):
                is_table_row.append(True)
            else:
                is_table_row.append(False)

        # Scan and pack consecutive table rows that contain a separator line
        result: List[Tuple[str, int, int]] = []
        i = 0
        while i < len(sentences):
            if is_table_row[i]:
                j = i
                sep_found = has_separator[i]
                while j + 1 < len(sentences) and is_table_row[j + 1]:
                    j += 1
                    if has_separator[j]:
                        sep_found = True
                if sep_found and (j - i + 1) >= 2:
                    # Pack into a single super-sentence tuple
                    combined_text = "".join(sentences[k][0] for k in range(i, j + 1))
                    result.append((combined_text, sentences[i][1], sentences[j][2]))
                    i = j + 1
                    continue
            result.append(sentences[i])
            i += 1

        return result

    def _split_sentences(self, text: str) -> List[Tuple[str, int, int]]:
        sentence_splitter = self._get_sentence_splitter()
        if sentence_splitter:
            try:
                return self._split_sentences_hanlp(sentence_splitter, text)
            except Exception as exc:
                logger.warning("hanlp_sentence_split_failed fallback=regex error={}", exc)
        return self._split_sentences_fallback(text)

    def _split_sentences_hanlp(self, sentence_splitter, text: str) -> List[Tuple[str, int, int]]:
        if hasattr(sentence_splitter, "predict"):
            raw_sentences = sentence_splitter.predict(text)
        else:
            raw_sentences = sentence_splitter(text)
        sentences = []
        cursor = 0
        for sent_text in raw_sentences:
            sent_text = str(sent_text)
            if not sent_text:
                continue
            pos = text.find(sent_text, cursor)
            if pos == -1:
                normalized = re.sub(r'\s+', '', sent_text)
                normalized_text = re.sub(r'\s+', '', text[cursor:])
                pos_in_normalized = normalized_text.find(normalized)
                if pos_in_normalized != -1:
                    pos = cursor
                    for _ in range(pos_in_normalized):
                        if cursor + _ < len(text) and text[cursor + _].isspace():
                            pos += 1
                        pos += 1
                    pos = cursor + pos_in_normalized
                else:
                    logger.warning("hanlp_sentence_unmapped text={}", sent_text[:50])
                    continue
            start = pos
            end = pos + len(sent_text) - 1
            sentences.append((sent_text, start, end))
            cursor = end + 1
        return sentences

    def _split_sentences_fallback(self, text: str) -> List[Tuple[str, int, int]]:
        parts = re.split(r'(?<=[。！？!?；;])(?=\s*[^\s])', text)
        result: List[Tuple[str, int, int]] = []
        cursor = 0
        for part in parts:
            if not part.strip():
                continue
            pos = text.find(part.strip(), cursor)
            if pos == -1:
                pos = cursor
            start = pos
            end = start + len(part) - 1
            if part.strip():
                result.append((part, start, end))
            cursor = end + 1
        return result

    def _compute_embeddings(self, sentences: List[str]) -> List[List[float]]:
        all_embeddings = []
        for i in range(0, len(sentences), self.embedding_batch_size):
            batch = sentences[i:i + self.embedding_batch_size]
            all_embeddings.extend(self.embeddings.embed_documents(batch))
        return all_embeddings

    @staticmethod
    def _similarity(vec_a: List[float], vec_b: List[float]) -> float:
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0
        return sum(a * b for a, b in zip(vec_a, vec_b))

    def _merge_sentences(
        self,
        sentences: List[Tuple[str, int, int]],
        similarities: List[float],
    ) -> List[List[Tuple[str, int, int]]]:
        breakpoints = [0]
        for i, sim in enumerate(similarities):
            if sim < self.similarity_threshold:
                breakpoints.append(i + 1)
        breakpoints.append(len(sentences))

        groups = []
        for b in range(len(breakpoints) - 1):
            start = breakpoints[b]
            end = breakpoints[b + 1]
            if start < end:
                groups.append(sentences[start:end])

        groups = self._enforce_max_size(groups)
        groups = self._enforce_min_size(groups)
        return groups

    def _enforce_max_size(
        self, groups: List[List[Tuple[str, int, int]]]
    ) -> List[List[Tuple[str, int, int]]]:
        result = []
        for group in groups:
            group_text_len = sum(len(s[0]) for s in group)
            if group_text_len <= self.max_chunk_size:
                result.append(group)
            else:
                current = []
                current_len = 0
                for sent in group:
                    sent_len = len(sent[0])
                    if current and current_len + sent_len > self.max_chunk_size:
                        if current:
                            result.append(current)
                        current = [sent]
                        current_len = sent_len
                    else:
                        current.append(sent)
                        current_len += sent_len
                if current:
                    result.append(current)
        return result

    def _enforce_min_size(
        self, groups: List[List[Tuple[str, int, int]]]
    ) -> List[List[Tuple[str, int, int]]]:
        merged = []
        buffer = []
        for group in groups:
            group_len = sum(len(s[0]) for s in group)
            if group_len < self.min_chunk_size:
                buffer.extend(group)
            else:
                if buffer:
                    group = buffer + group
                    buffer = []
                merged.append(group)
        if buffer:
            if merged:
                merged[-1] = merged[-1] + buffer
            else:
                merged.append(buffer)
        return merged

    def _create_documents(
        self,
        source_doc: Document,
        sentence_groups: List[List[Tuple[str, int, int]]],
    ) -> List[Document]:
        documents = []
        for group in sentence_groups:
            if not group:
                continue
            text = "".join(s[0] for s in group).strip()
            if not text:
                continue
            start = group[0][1]
            end = group[-1][2] + 1

            metadata = copy.deepcopy(source_doc.metadata)
            base_offset = source_doc.metadata.get("source_start")
            if not isinstance(base_offset, int):
                base_offset = 0
            metadata["source_start"] = base_offset + start
            metadata["source_end"] = base_offset + end
            metadata["chunk_type"] = "text"
            self._map_bbox_metadata(metadata, source_doc.metadata, start, end)

            # Override chunk_type for content-detected (metadata-free) table chunks
            if metadata["chunk_type"] == "text" and re.search(
                r'^\|[\s:]*-{3,}[\s:]*\|', text, re.MULTILINE
            ):
                metadata["chunk_type"] = "Table"

            documents.append(Document(page_content=text, metadata=metadata))
        return documents

    def _map_bbox_metadata(self, metadata: dict, source_metadata: dict, start: int, end: int):
        indexes = source_metadata.get("indexes", [])
        bboxes = source_metadata.get("bboxes", [])
        pages = source_metadata.get("pages", [])
        types = source_metadata.get("types", [])

        if indexes and bboxes and start >= 0:
            try:
                from bisheng_langchain.text_splitter import IntervalSearch
                searcher = IntervalSearch(indexes)
                norm_inter = searcher.find([start, end])
                chunk_bboxes = []
                for i in range(norm_inter[0], norm_inter[1] + 1):
                    item = {"bbox": bboxes[i]}
                    if pages and i < len(pages):
                        item["page"] = pages[i]
                    chunk_bboxes.append(item)
                metadata["chunk_bboxes"] = chunk_bboxes
                if types:
                    from collections import Counter
                    type_counts = Counter(
                        types[i] for i in range(norm_inter[0], min(norm_inter[1] + 1, len(types)))
                    )
                    if type_counts:
                        metadata["chunk_type"] = type_counts.most_common(1)[0][0]
            except Exception as exc:
                logger.warning("embedding_chunking_bbox_map_failed error={}", exc)
                metadata["chunk_bboxes"] = ""
        else:
            metadata["chunk_bboxes"] = ""

    def _single_sentence_document(self, doc: Document, sentences) -> List[Document]:
        if not sentences:
            return []
        text = sentences[0][0]
        start = sentences[0][1]
        end = sentences[0][2] + 1
        metadata = copy.deepcopy(doc.metadata)
        base_offset = doc.metadata.get("source_start")
        if not isinstance(base_offset, int):
            base_offset = 0
        metadata["source_start"] = base_offset + start
        metadata["source_end"] = base_offset + end
        if re.search(r'^\|[\s:]*-{3,}[\s:]*\|', text, re.MULTILINE):
            metadata["chunk_type"] = "Table"
        else:
            metadata["chunk_type"] = "text"
        metadata["chunk_bboxes"] = ""
        return [Document(page_content=text, metadata=metadata)]

    def _add_overlap_context(self, documents: List[Document]) -> List[Document]:
        if self.chunk_overlap <= 0 or len(documents) < 2:
            return documents

        result = []
        for i, doc in enumerate(documents):
            if i > 0:
                prev_text = result[-1].page_content
                overlap_text = prev_text[-self.chunk_overlap:].strip()
                if overlap_text:
                    metadata = copy.deepcopy(doc.metadata)
                    metadata["overlap_context"] = overlap_text
                    result.append(Document(page_content=doc.page_content, metadata=metadata))
                    continue
            result.append(doc)
        return result
