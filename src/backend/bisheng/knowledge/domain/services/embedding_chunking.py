import copy
import re
import time
from typing import Iterable, List, Optional, Tuple

from langchain.schema.document import Document
from langchain_core.embeddings import Embeddings
from loguru import logger


class EmbeddingChunkingError(Exception):
    pass


SENTENCE_END_RE = re.compile(r'[。！？!?；;]\s*[”’"\')）】》]*$')
SHORT_FRAGMENT_MAX_LEN = 20
TOC_HEADING_RE = re.compile(r'^(目录|contents|table\s+of\s+contents)$', re.I)
TOC_NUMBER_RE = re.compile(r'^[ivxlcdm\d一二三四五六七八九十百]+$', re.I)
TOC_ENTRY_PREFIX_RE = re.compile(
    r'^('
    r'第?[一二三四五六七八九十百]+[章节篇部分、.．]'
    r'|[（(]?[一二三四五六七八九十百\d]+[）).．、]'
    r'|\d+(?:\.\d+)*\s+'
    r'|[A-Z][.)]'
    r'|chapter\s+\d+'
    r'|section\s+\d+'
    r')',
    re.I,
)
TOC_LEADER_RE = re.compile(r'(\.{2,}|…+|⋯+|·{2,}|_{3,}|-{3,})')
TOC_ENTRY_END_RE = re.compile(r'([.\s…⋯·_-]{2,})([ivxlcdm\d一二三四五六七八九十百]+)$', re.I)
TOC_TRAILING_PAGE_RE = re.compile(r'\s+[ivxlcdm\d一二三四五六七八九十百]+$', re.I)


class EmbeddingChunkingStrategy:

    def __init__(
        self,
        embeddings: Embeddings,
        min_chunk_size: int = 100,
        max_chunk_size: int = 1200,
        similarity_threshold: float = 0.5,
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

        toc_ranges = self._detect_toc_ranges(source_text)
        if toc_ranges:
            documents: List[Document] = []
            cursor = 0
            for start, end in toc_ranges:
                if cursor < start:
                    documents.extend(self._split_text_segment(doc, cursor, start))
                toc_doc = self._create_toc_document(doc, start, end)
                if toc_doc:
                    documents.append(toc_doc)
                cursor = end
            if cursor < len(source_text):
                documents.extend(self._split_text_segment(doc, cursor, len(source_text)))
            return self._add_overlap_context(documents)

        documents = self._split_text_segment(doc, 0, len(source_text))
        return self._add_overlap_context(documents)

    def _split_text_segment(self, doc: Document, start: int, end: int) -> List[Document]:
        source_text = doc.page_content[start:end]
        if not source_text or not source_text.strip():
            return []

        metadata = copy.deepcopy(doc.metadata)
        base_offset = doc.metadata.get("source_start")
        if not isinstance(base_offset, int):
            base_offset = 0
        metadata["source_start"] = base_offset + start
        metadata["_bbox_source_text"] = doc.page_content

        segment_doc = Document(page_content=source_text, metadata=metadata)
        sentences = self._split_sentences(source_text)
        if len(sentences) < 2:
            return self._single_sentence_document(segment_doc, sentences)

        # Pack consecutive table sentences into super-sentences
        sentences = self._pack_table_sentences(sentences)

        sentence_texts = [s[0] for s in sentences]
        embeddings = self._compute_embeddings(sentence_texts)

        similarities = []
        for i in range(len(embeddings) - 1):
            sim = self._similarity(embeddings[i], embeddings[i + 1])
            similarities.append(sim)

        groups = self._merge_sentences(sentences, similarities)
        return self._create_documents(segment_doc, groups)

    def _create_toc_document(self, source_doc: Document, start: int, end: int) -> Optional[Document]:
        text = self._drop_pdf_page_boundary_lines(source_doc.page_content[start:end])[0].strip()
        if not text:
            return None

        metadata = copy.deepcopy(source_doc.metadata)
        base_offset = source_doc.metadata.get("source_start")
        if not isinstance(base_offset, int):
            base_offset = 0
        metadata["source_start"] = base_offset + start
        metadata["source_end"] = base_offset + end
        metadata["chunk_type"] = "toc"
        self._map_bbox_metadata(metadata, source_doc.metadata, start, end, source_doc.page_content)
        metadata.pop("_bbox_source_text", None)
        return Document(page_content=text, metadata=metadata)

    @staticmethod
    def _iter_lines_with_offsets(text: str) -> List[Tuple[str, int, int]]:
        lines = []
        cursor = 0
        for line in text.splitlines(keepends=True):
            start = cursor
            cursor += len(line)
            lines.append((line, start, cursor))
        if not lines and text:
            lines.append((text, 0, len(text)))
        return lines

    @staticmethod
    def _normalize_toc_heading(text: str) -> str:
        return re.sub(r'\s+', '', text.strip()).lower()

    def _is_toc_heading_at(self, lines: List[Tuple[str, int, int]], index: int) -> Tuple[bool, int]:
        stripped = lines[index][0].strip()
        normalized = self._normalize_toc_heading(stripped)
        if TOC_HEADING_RE.match(stripped) or normalized == "目录":
            return True, index + 1

        if normalized == "目" and index + 1 < len(lines):
            next_normalized = self._normalize_toc_heading(lines[index + 1][0])
            if next_normalized == "录":
                return True, index + 2

        return False, index + 1

    @staticmethod
    def _is_standalone_page_number(line: str) -> bool:
        stripped = line.strip()
        return bool(stripped) and bool(TOC_NUMBER_RE.fullmatch(stripped))

    def _is_toc_entry_line(self, line: str) -> bool:
        stripped = line.strip()
        if not stripped or len(stripped) > 220:
            return False
        if self._is_standalone_page_number(stripped):
            return False

        has_leader = bool(TOC_LEADER_RE.search(stripped))
        ends_with_page = bool(TOC_ENTRY_END_RE.search(stripped))
        has_trailing_page = bool(TOC_TRAILING_PAGE_RE.search(stripped))
        has_prefix = bool(TOC_ENTRY_PREFIX_RE.match(stripped))
        english_entry = bool(re.match(r'^[A-Z][A-Za-z0-9 ,:;()/-]{2,}', stripped)) and ends_with_page
        return has_leader or (has_prefix and (ends_with_page or has_trailing_page)) or english_entry

    def _detect_toc_ranges(self, text: str) -> List[Tuple[int, int]]:
        lines = self._iter_lines_with_offsets(text)
        ranges: List[Tuple[int, int]] = []
        index = 0

        while index < len(lines):
            is_heading, content_index = self._is_toc_heading_at(lines, index)
            if not is_heading:
                index += 1
                continue

            entries = 0
            last_entry_end = -1
            scan_index = content_index
            max_scan_end = min(len(lines), content_index + 250)

            while scan_index < max_scan_end:
                line, _, line_end = lines[scan_index]
                stripped = line.strip()

                if not stripped:
                    scan_index += 1
                    continue

                if entries >= 2 and self._is_standalone_page_number(stripped):
                    break

                if self._is_toc_entry_line(stripped):
                    entries += 1
                    last_entry_end = line_end
                    scan_index += 1
                    continue

                if entries >= 2:
                    break

                scan_index += 1

            if entries >= 2 and last_entry_end > lines[index][1]:
                ranges.append((lines[index][1], last_entry_end))
                index = scan_index
            else:
                index += 1

        return ranges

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
        normalized_text, offset_map = self._normalize_pdf_linebreaks(text)
        sentence_splitter = self._get_sentence_splitter()
        if sentence_splitter:
            try:
                sentences = self._split_sentences_hanlp(sentence_splitter, normalized_text)
                return self._merge_short_fragments(
                    self._restore_sentence_offsets(sentences, offset_map)
                )
            except Exception as exc:
                logger.warning("hanlp_sentence_split_failed fallback=regex error={}", exc)
        sentences = self._split_sentences_fallback(normalized_text)
        return self._merge_short_fragments(
            self._restore_sentence_offsets(sentences, offset_map)
        )

    @staticmethod
    def _is_cjk_char(char: str) -> bool:
        return bool(re.match(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]', char))

    @staticmethod
    def _line_fragment(text: str, start: int, step: int) -> str:
        chars = []
        index = start
        while 0 <= index < len(text) and text[index] not in {'\n', '\r'}:
            chars.append(text[index])
            index += step
        return ''.join(reversed(chars) if step < 0 else chars).strip()

    @staticmethod
    def _is_pdf_page_boundary_line(line: str) -> bool:
        stripped = line.strip()
        if re.fullmatch(r'\d{1,4}', stripped):
            return True
        if re.fullmatch(r'-{0,5}\s*page\s+\d{1,4}\s*-{0,5}', stripped, re.I):
            return True
        if re.fullmatch(r'第\s*\d{1,4}\s*页', stripped):
            return True
        return False

    @classmethod
    def _is_pdf_page_boundary_text(cls, text: str) -> bool:
        return cls._is_pdf_page_boundary_line(text)

    @staticmethod
    def _rstrip_linebreaks(chars: List[str], offsets: List[int]):
        while chars and chars[-1] in {'\n', '\r'}:
            chars.pop()
            offsets.pop()

    def _drop_pdf_page_boundary_lines(self, text: str) -> Tuple[str, List[int]]:
        normalized_chars: List[str] = []
        offset_map: List[int] = []
        cursor = 0
        dropping_page_gap = False

        for line in text.splitlines(keepends=True):
            line_start = cursor
            cursor += len(line)
            if self._is_pdf_page_boundary_line(line):
                self._rstrip_linebreaks(normalized_chars, offset_map)
                dropping_page_gap = True
                continue
            if dropping_page_gap and not line.strip():
                continue
            dropping_page_gap = False
            for offset, char in enumerate(line):
                normalized_chars.append(char)
                offset_map.append(line_start + offset)

        return ''.join(normalized_chars), offset_map

    def _is_protected_short_heading_break(self, text: str, index: int) -> bool:
        prev_fragment = self._line_fragment(text, index - 1, -1)
        next_fragment = self._line_fragment(text, index + 1, 1)
        return prev_fragment + next_fragment in {"目录", "附录"}

    def _normalize_pdf_linebreaks(self, text: str) -> Tuple[str, List[int]]:
        """Remove PDF hard line breaks inside Chinese words while preserving offsets."""
        text, base_offset_map = self._drop_pdf_page_boundary_lines(text)
        normalized_chars: List[str] = []
        offset_map: List[int] = []
        length = len(text)

        for index, char in enumerate(text):
            if char == '\r':
                continue

            if char == '\n':
                prev_char = text[index - 1] if index > 0 else ''
                next_char = text[index + 1] if index + 1 < length else ''
                is_single_newline = (
                    prev_char not in {'', '\n', '\r'}
                    and next_char not in {'', '\n', '\r'}
                )
                if (
                    is_single_newline
                    and self._is_cjk_char(prev_char)
                    and self._is_cjk_char(next_char)
                    and not self._is_protected_short_heading_break(text, index)
                ):
                    continue

            normalized_chars.append(char)
            offset_map.append(base_offset_map[index])

        return ''.join(normalized_chars), offset_map

    @staticmethod
    def _restore_sentence_offsets(
        sentences: List[Tuple[str, int, int]],
        offset_map: List[int],
    ) -> List[Tuple[str, int, int]]:
        if not offset_map:
            return []

        restored: List[Tuple[str, int, int]] = []
        max_index = len(offset_map) - 1
        for text, start, end in sentences:
            if not text.strip():
                continue
            start = max(0, min(start, max_index))
            end = max(0, min(end, max_index))
            restored.append((text, offset_map[start], offset_map[end]))
        return restored

    @staticmethod
    def _merge_short_fragments(
        sentences: List[Tuple[str, int, int]],
    ) -> List[Tuple[str, int, int]]:
        if len(sentences) < 2:
            return sentences

        merged: List[Tuple[str, int, int]] = []
        index = 0
        while index < len(sentences):
            text, start, end = sentences[index]
            while index + 1 < len(sentences):
                next_text, _, next_end = sentences[index + 1]
                current_ends_sentence = bool(SENTENCE_END_RE.search(text.strip()))
                next_len = len(next_text.strip())
                if current_ends_sentence or next_len > SHORT_FRAGMENT_MAX_LEN:
                    break
                text = text.rstrip() + next_text.lstrip()
                end = next_end
                index += 1
            merged.append((text, start, end))
            index += 1
        return merged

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
        buffer_len = 0
        for group in groups:
            group_len = sum(len(s[0]) for s in group)
            if group_len < self.min_chunk_size:
                if buffer and buffer_len + group_len > self.max_chunk_size:
                    merged.append(buffer)
                    buffer = []
                    buffer_len = 0
                buffer.extend(group)
                buffer_len += group_len
                if buffer_len >= self.min_chunk_size:
                    merged.append(buffer)
                    buffer = []
                    buffer_len = 0
            else:
                if buffer:
                    if buffer_len + group_len <= self.max_chunk_size:
                        group = buffer + group
                    else:
                        merged.append(buffer)
                    buffer = []
                    buffer_len = 0
                merged.append(group)
        if buffer:
            if merged and sum(len(s[0]) for s in merged[-1]) + buffer_len <= self.max_chunk_size:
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
            metadata["quality_flags"] = self._append_quality_flag(
                metadata.get("quality_flags"), "semantic_chunk"
            )
            self._map_bbox_metadata(
                metadata,
                source_doc.metadata,
                start,
                end,
                source_doc.metadata.get("_bbox_source_text") or source_doc.page_content,
            )
            metadata.pop("_bbox_source_text", None)

            # Override chunk_type for content-detected (metadata-free) table chunks
            if metadata["chunk_type"] == "text" and re.search(
                r'^\|[\s:]*-{3,}[\s:]*\|', text, re.MULTILINE
            ):
                metadata["chunk_type"] = "Table"

            documents.append(Document(page_content=text, metadata=metadata))
        return documents

    def _map_bbox_metadata(
        self,
        metadata: dict,
        source_metadata: dict,
        start: int,
        end: int,
        source_text: str = "",
    ):
        indexes = source_metadata.get("indexes", [])
        bboxes = source_metadata.get("bboxes", [])
        pages = source_metadata.get("pages", [])
        types = source_metadata.get("types", [])

        if indexes and bboxes and start >= 0:
            try:
                from bisheng_langchain.text_splitter import IntervalSearch
                searcher = IntervalSearch(indexes)
                base_offset = source_metadata.get("source_start")
                if not isinstance(base_offset, int):
                    base_offset = 0
                query_start = base_offset + start
                query_end = base_offset + end
                norm_inter = searcher.find([query_start, query_end])
                chunk_bboxes = []
                for i in range(norm_inter[0], norm_inter[1] + 1):
                    if source_text and i < len(indexes):
                        item_start, item_end = indexes[i]
                        item_text = source_text[item_start:item_end + 1]
                        if self._is_pdf_page_boundary_text(item_text):
                            continue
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
        metadata["quality_flags"] = self._append_quality_flag(
            metadata.get("quality_flags"), "semantic_chunk"
        )
        metadata["chunk_bboxes"] = ""
        metadata.pop("_bbox_source_text", None)
        return [Document(page_content=text, metadata=metadata)]

    @staticmethod
    def _append_quality_flag(value: Optional[str], flag: str) -> str:
        flags = [one for one in (value or "").split(",") if one]
        if flag not in flags:
            flags.append(flag)
        return ",".join(flags)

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
