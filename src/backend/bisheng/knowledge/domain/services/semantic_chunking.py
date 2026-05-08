import copy
import json
import re
import unicodedata
from bisect import bisect_left
from collections import Counter
from typing import Any, Iterable, List

from langchain.schema.document import Document
from loguru import logger

from bisheng_langchain.text_splitter import IntervalSearch


class SemanticChunkingError(Exception):
    pass


class SemanticChunkingStrategy:
    def __init__(
            self,
            llm: Any,
            min_chunk_size: int = 100,
            max_chunk_size: int = 1200,
            chunk_overlap: int = 80,
            max_chars_per_request: int = 100000,
    ):
        self.llm = llm
        self.min_chunk_size = min_chunk_size
        self.max_chunk_size = max_chunk_size
        self.chunk_overlap = chunk_overlap
        self.max_chars_per_request = max_chars_per_request
        self.small_chunk_merge_size = 300

    def split_documents(self, documents: Iterable[Document]) -> List[Document]:
        result: List[Document] = []
        for doc in documents:
            result.extend(self._split_one_document(doc))
        if not result:
            raise SemanticChunkingError("semantic chunking returned no chunks")
        return result

    async def async_split_documents(self, documents: Iterable[Document]) -> List[Document]:
        result: List[Document] = []
        for doc in documents:
            result.extend(await self._async_split_one_document(doc))
        if not result:
            raise SemanticChunkingError("semantic chunking returned no chunks")
        return result

    def _split_one_document(self, doc: Document) -> List[Document]:
        chunks: List[str] = []
        for block in self._pre_split(doc.page_content):
            chunks.extend(self._call_llm(block))
        chunks = self._post_process(chunks)
        return self._create_documents(doc, chunks)

    async def _async_split_one_document(self, doc: Document) -> List[Document]:
        chunks: List[str] = []
        for block in self._pre_split(doc.page_content):
            chunks.extend(await self._async_call_llm(block))
        chunks = self._post_process(chunks)
        return self._create_documents(doc, chunks)

    def _pre_split(self, text: str) -> List[str]:
        paragraphs = [p for p in re.split(r'(\n\s*\n)', text) if p]
        if not paragraphs:
            return []

        blocks: List[str] = []
        current: List[str] = []
        current_size = 0
        for paragraph in paragraphs:
            paragraph_size = len(paragraph)
            if current and current_size + paragraph_size > self.max_chars_per_request:
                blocks.append(''.join(current).strip())
                current = [paragraph]
                current_size = paragraph_size
            elif paragraph_size > self.max_chars_per_request:
                if current:
                    blocks.append(''.join(current).strip())
                    current = []
                    current_size = 0
                blocks.extend(self._split_large_text(paragraph, self.max_chars_per_request))
            else:
                current.append(paragraph)
                current_size += paragraph_size
        if current:
            blocks.append(''.join(current).strip())
        return [block for block in blocks if block]

    def _call_llm(self, text: str) -> List[str]:
        response = self.llm.invoke(self._build_prompt(text))
        return self._parse_response(getattr(response, "content", response), text)

    async def _async_call_llm(self, text: str) -> List[str]:
        response = await self.llm.ainvoke(self._build_prompt(text))
        return self._parse_response(getattr(response, "content", response), text)

    def _build_prompt(self, text: str) -> str:
        return f"""你是一个制度/公文类文档的结构化语义切分工具。请把【待切分文本】切分为多个语义完整、边界清晰的片段。

切分优先级（必须按顺序判断）：
1. 章：如“第一章”“第1章”，章标题是最高优先级边界。
2. 节：如“第一节”“第1节”。
3. 条：如“第一条”“第1条”，制度、细则、办法类文档优先按条组织。
4. 款：如“（一）”“（二）”“(1)”“1）”。
5. 项：如“1.”“1、”“（1）”。
6. 自然段：只有上级结构无法继续拆分时，才按自然段或完整句子拆分。

硬性要求：
1. 每个 chunk 必须从完整结构标题、完整编号项或完整句子开始，不允许从半句话、列表项中间、条件描述中间开始。
2. 只能复制原文内容，不允许改写、总结、翻译、补充或删除原文。
3. 每个 chunk 尽量保持在 {self.min_chunk_size}-{self.max_chunk_size} 字符之间。
4. 如果“条”超过 {self.max_chunk_size} 字符，优先按款拆；款仍过长再按项拆；项仍过长才按自然段或句号拆。
5. `![...](...)` 图片 markdown 是辅助内容：不需要保留，不要把图片单独作为 chunk，不要把图片路径作为语义边界依据。
6. 返回严格 JSON，不要返回 markdown 代码块，不要输出解释。

JSON 格式：
{{
  "chunks": [
    {{"content": "原文片段1"}},
    {{"content": "原文片段2"}}
  ]
}}

【待切分文本】
{text}
"""

    def _parse_response(self, response: Any, source_text: str) -> List[str]:
        if not isinstance(response, str):
            response = str(response)
        try:
            payload = self._extract_json(response)
        except SemanticChunkingError as exc:
            result = self._extract_plain_text_chunks(response)
            if result:
                try:
                    self._validate_chunks(result, source_text)
                    return result
                except SemanticChunkingError:
                    pass
            raise exc
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            try:
                data = json.loads(self._repair_json_backslashes(payload))
            except json.JSONDecodeError:
                result = self._extract_content_fields_loose(payload)
                if result:
                    self._validate_chunks(result, source_text)
                    return result
                raise SemanticChunkingError(f"invalid semantic chunking json: {exc}") from exc

        chunks = data.get("chunks") if isinstance(data, dict) else data
        if not isinstance(chunks, list):
            raise SemanticChunkingError("semantic chunking json missing chunks")

        result = []
        for chunk in chunks:
            content = chunk.get("content") if isinstance(chunk, dict) else chunk
            if not isinstance(content, str):
                continue
            content = content.strip()
            if content:
                result.append(content)
        self._validate_chunks(result, source_text)
        return result

    @staticmethod
    def _extract_json(text: str) -> str:
        fenced = re.search(r'```(?:json)?\s*(.*?)```', text, flags=re.S | re.I)
        if fenced:
            text = fenced.group(1).strip()
        object_start = text.find('{')
        array_start = text.find('[')
        candidates = [pos for pos in (object_start, array_start) if pos != -1]
        if not candidates:
            raise SemanticChunkingError("semantic chunking response is not json")
        start = min(candidates)
        end_char = '}' if start == object_start else ']'
        end = text.rfind(end_char)
        if start == -1 or end == -1 or end <= start:
            raise SemanticChunkingError("semantic chunking response is not json")
        return text[start:end + 1]

    @staticmethod
    def _extract_plain_text_chunks(text: str) -> List[str]:
        text = re.sub(r'```(?:json|text)?', '', text, flags=re.I).replace('```', '').strip()
        if not text:
            return []

        bullet_pattern = re.compile(r'(?m)^\s*(?:[-*]|\d+[.)、])\s+(.+?)(?=^\s*(?:[-*]|\d+[.)、])\s+|\Z)', re.S)
        bullet_chunks = [match.group(1).strip() for match in bullet_pattern.finditer(text)]
        if bullet_chunks:
            return [chunk for chunk in bullet_chunks if chunk]

        blocks = [block.strip() for block in re.split(r'\n\s*\n', text) if block.strip()]
        if len(blocks) > 1:
            return blocks
        return [text]

    @staticmethod
    def _escape_invalid_json_backslashes(text: str) -> str:
        result = []
        in_string = False
        escaped = False
        valid_escapes = {'"', '\\', '/', 'b', 'f', 'n', 'r', 't', 'u'}
        for index, char in enumerate(text):
            if not in_string:
                result.append(char)
                if char == '"':
                    in_string = True
                continue

            if escaped:
                if char not in valid_escapes:
                    result.append('\\\\')
                    result.append(char)
                else:
                    result.append('\\')
                    result.append(char)
                escaped = False
                continue

            if char == '\\':
                escaped = True
                continue
            if char == '"':
                in_string = False
            result.append(char)

        if escaped:
            result.append('\\\\')
        return ''.join(result)

    @classmethod
    def _extract_content_fields_loose(cls, text: str) -> List[str]:
        chunks: List[str] = []
        key_pattern = re.compile(r'"content"\s*:\s*"')
        cursor = 0
        while True:
            match = key_pattern.search(text, cursor)
            if not match:
                break
            pos = match.end()
            chars: List[str] = []
            escaped = False
            while pos < len(text):
                char = text[pos]
                if escaped:
                    chars.append('\\')
                    chars.append(char)
                    escaped = False
                    pos += 1
                    continue
                if char == '\\':
                    escaped = True
                    pos += 1
                    continue
                if char == '"' and cls._looks_like_json_string_end(text, pos):
                    break
                chars.append(char)
                pos += 1
            if pos >= len(text):
                break
            content = cls._decode_loose_json_string(''.join(chars)).strip()
            if content:
                chunks.append(content)
            cursor = pos + 1
        return chunks

    @staticmethod
    def _looks_like_json_string_end(text: str, quote_pos: int) -> bool:
        pos = quote_pos + 1
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos >= len(text) or text[pos] not in "},":
            return False
        return True

    @classmethod
    def _decode_loose_json_string(cls, value: str) -> str:
        repaired = cls._repair_json_backslashes(value)
        repaired = repaired.replace('"', '\\"')
        try:
            return json.loads(f'"{repaired}"')
        except json.JSONDecodeError:
            return value.replace('\\n', '\n').replace('\\r', '\r').replace('\\"', '"')

    @classmethod
    def _repair_json_backslashes(cls, text: str) -> str:
        text = cls._escape_windows_path_backslashes(text)
        return cls._escape_invalid_json_backslashes(text)

    @staticmethod
    def _escape_windows_path_backslashes(text: str) -> str:
        pattern = re.compile(r'([A-Za-z]:\\(?:[^"\\]|\\.)*)')

        def replace(match: re.Match) -> str:
            return match.group(1).replace('\\', '\\\\')

        return pattern.sub(replace, text)

    @staticmethod
    def _normalize_text(text: str) -> str:
        return re.sub(r'\s+', '', text)

    @staticmethod
    def _is_ignorable_char(char: str, ignore_punctuation: bool) -> bool:
        if char.isspace():
            return True
        if ignore_punctuation:
            category = unicodedata.category(char)
            return category.startswith("P") or category.startswith("S")
        return False

    @classmethod
    def _normalize_with_mapping(cls, text: str, ignore_punctuation: bool = False) -> tuple[str, List[int]]:
        chars = []
        mapping = []
        for index, char in enumerate(text):
            if cls._is_ignorable_char(char, ignore_punctuation):
                continue
            chars.append(char.casefold())
            mapping.append(index)
        return ''.join(chars), mapping

    @classmethod
    def _normalize_for_match(cls, text: str, ignore_punctuation: bool = False) -> str:
        normalized, _ = cls._normalize_with_mapping(text, ignore_punctuation=ignore_punctuation)
        return normalized

    @staticmethod
    def _preview_text(text: str, length: int = 50) -> str:
        return (text or "").replace("\r", "\\r").replace("\n", "\\n")[:length]

    @staticmethod
    def _tail_text(text: str, length: int = 50) -> str:
        return (text or "").replace("\r", "\\r").replace("\n", "\\n")[-length:]

    def _find_normalized_range(
            self,
            source_text: str,
            chunk: str,
            cursor: int,
            ignore_punctuation: bool,
    ) -> tuple[int, int]:
        normalized_source, source_mapping = self._normalize_with_mapping(
            source_text, ignore_punctuation=ignore_punctuation
        )
        normalized_chunk = self._normalize_for_match(chunk, ignore_punctuation=ignore_punctuation)
        if not normalized_chunk or not source_mapping:
            return -1, -1

        normalized_cursor = bisect_left(source_mapping, cursor)
        normalized_pos = normalized_source.find(normalized_chunk, normalized_cursor)
        if normalized_pos != -1:
            start = source_mapping[normalized_pos]
            end = source_mapping[normalized_pos + len(normalized_chunk) - 1]
            return start, end

        # Some PDFs contain page headers/footers inside the source text that LLMs omit.
        # If both ends can be located in order, keep the original source span.
        if len(normalized_chunk) < 24:
            return -1, -1
        anchor_len = min(40, max(12, len(normalized_chunk) // 8))
        head = normalized_chunk[:anchor_len]
        tail = normalized_chunk[-anchor_len:]
        head_pos = normalized_source.find(head, normalized_cursor)
        if head_pos == -1:
            return -1, -1
        tail_pos = normalized_source.find(tail, head_pos + anchor_len)
        if tail_pos == -1:
            return -1, -1

        source_span_len = tail_pos + anchor_len - head_pos
        max_reasonable_span = len(normalized_chunk) * 2 + 500
        if source_span_len > max_reasonable_span:
            return -1, -1

        return source_mapping[head_pos], source_mapping[tail_pos + anchor_len - 1]

    def _find_chunk_range(
            self,
            source_text: str,
            chunk: str,
            cursor: int = 0,
            allow_global_retry: bool = True,
    ) -> tuple[int, int]:
        pos = source_text.find(chunk, cursor)
        if pos != -1:
            return pos, pos + len(chunk) - 1

        start, end = self._find_normalized_range(
            source_text, chunk, cursor, ignore_punctuation=False
        )
        if start != -1:
            return start, end
        start, end = self._find_normalized_range(
            source_text, chunk, cursor, ignore_punctuation=True
        )
        if start != -1:
            return start, end
        start, end = self._find_range_ignoring_source_noise(source_text, chunk, cursor)
        if start != -1:
            return start, end
        start, end = self._find_anchor_tolerant_range(source_text, chunk, cursor)
        if start != -1:
            return start, end

        if allow_global_retry and cursor > 0:
            start, end = self._find_chunk_range(
                source_text, chunk, 0, allow_global_retry=False
            )
            if start != -1:
                logger.info(
                    "semantic_chunk_mapped_before_cursor cursor={} start={} end={} head={}",
                    cursor,
                    start,
                    end,
                    self._preview_text(chunk),
                )
                return start, end
        return -1, -1

    @classmethod
    def _find_anchor_tolerant_range(
            cls,
            source_text: str,
            chunk: str,
            cursor: int = 0,
    ) -> tuple[int, int]:
        cleaned_source, source_mapping = cls._remove_source_noise_with_mapping(source_text)
        normalized_source, normalized_source_mapping = cls._normalize_with_mapping(
            cleaned_source, ignore_punctuation=True
        )
        normalized_chunk = cls._normalize_for_match(
            cls._remove_source_noise(chunk), ignore_punctuation=True
        )
        if len(normalized_chunk) < 80 or not normalized_source_mapping:
            return -1, -1

        anchor_len = min(80, max(24, len(normalized_chunk) // 12))
        head = normalized_chunk[:anchor_len]
        tail = normalized_chunk[-anchor_len:]
        normalized_cursor = bisect_left(normalized_source_mapping, bisect_left(source_mapping, cursor))
        head_pos = normalized_source.find(head, normalized_cursor)
        if head_pos == -1:
            return -1, -1
        tail_pos = normalized_source.find(tail, head_pos + anchor_len)
        if tail_pos == -1:
            return -1, -1

        span_len = tail_pos + anchor_len - head_pos
        max_span_len = int(len(normalized_chunk) * 1.25) + 200
        if span_len > max_span_len:
            return -1, -1

        source_window = normalized_source[head_pos:tail_pos + anchor_len]
        common_chars = cls._ordered_common_chars(normalized_chunk, source_window)
        if common_chars / len(normalized_chunk) < 0.92:
            return -1, -1

        cleaned_start = normalized_source_mapping[head_pos]
        cleaned_end = normalized_source_mapping[tail_pos + anchor_len - 1]
        logger.info(
            "semantic_chunk_anchor_tolerant_match chunk_len={} source_span_len={} similarity={:.3f} head={}",
            len(normalized_chunk),
            span_len,
            common_chars / len(normalized_chunk),
            cls._preview_text(chunk),
        )
        return source_mapping[cleaned_start], source_mapping[cleaned_end]

    @staticmethod
    def _ordered_common_chars(left: str, right: str) -> int:
        row = [0] * (len(right) + 1)
        for left_char in left:
            previous = 0
            for index, right_char in enumerate(right, start=1):
                saved = row[index]
                if left_char == right_char:
                    row[index] = previous + 1
                elif row[index - 1] > row[index]:
                    row[index] = row[index - 1]
                previous = saved
        return row[-1]

    @classmethod
    def _find_range_ignoring_source_noise(
            cls,
            source_text: str,
            chunk: str,
            cursor: int = 0,
    ) -> tuple[int, int]:
        cleaned_source, source_mapping = cls._remove_source_noise_with_mapping(source_text)
        if cleaned_source == source_text:
            return -1, -1

        cleaned_cursor = bisect_left(source_mapping, cursor)
        cleaned_chunk = cls._remove_source_noise(chunk)
        normalized_source, normalized_mapping = cls._normalize_with_mapping(
            cleaned_source, ignore_punctuation=True
        )
        normalized_chunk = cls._normalize_for_match(cleaned_chunk, ignore_punctuation=True)
        if not normalized_chunk or not normalized_source:
            return -1, -1

        normalized_cursor = bisect_left(normalized_mapping, cleaned_cursor)
        normalized_pos = normalized_source.find(normalized_chunk, normalized_cursor)
        if normalized_pos == -1:
            return -1, -1

        cleaned_start = normalized_mapping[normalized_pos]
        cleaned_end = normalized_mapping[normalized_pos + len(normalized_chunk) - 1]
        return source_mapping[cleaned_start], source_mapping[cleaned_end]

    @classmethod
    def _remove_source_noise(cls, text: str) -> str:
        cleaned, _ = cls._remove_source_noise_with_mapping(text)
        return cleaned

    @classmethod
    def _remove_source_noise_with_mapping(cls, text: str) -> tuple[str, List[int]]:
        chars: List[str] = []
        mapping: List[int] = []
        offset = 0
        for line in text.splitlines(keepends=True):
            line_body = line.rstrip("\r\n")
            line_start = offset
            offset += len(line)
            if cls._is_source_noise_line(line_body):
                continue
            for index, char in enumerate(line):
                chars.append(char)
                mapping.append(line_start + index)
        return ''.join(chars), mapping

    @staticmethod
    def _is_source_noise_line(line: str) -> bool:
        stripped = re.sub(r'\s+', '', line.strip())
        if not stripped:
            return False
        noise_patterns = [
            r'^第\d+页共\d+页$',
            r'^\d+/\d+$',
            r'^-\d+-$',
        ]
        return any(re.match(pattern, stripped) for pattern in noise_patterns)

    def _validate_chunks(self, chunks: List[str], source_text: str):
        if not chunks:
            raise SemanticChunkingError("semantic chunking returned empty chunks")
        cursor = 0
        covered_ranges: List[tuple[int, int]] = []
        unmapped_count = 0
        unmapped_table_count = 0
        for chunk in chunks:
            start, end = self._find_chunk_range(source_text, chunk, cursor)
            if start == -1:
                if self._is_table_like_chunk(chunk):
                    unmapped_table_count += 1
                    logger.warning(
                        "semantic_chunk_unmapped_table_accepted index={} head={} tail={}",
                        unmapped_table_count,
                        self._preview_text(chunk),
                        self._tail_text(chunk),
                    )
                    continue
                unmapped_count += 1
                logger.warning(
                    "semantic_chunk_unmapped_ignored index={} head={} tail={}",
                    unmapped_count,
                    self._preview_text(chunk),
                    self._tail_text(chunk),
                )
                continue
            cursor = max(cursor, end + 1)
            covered_ranges.append((start, end))

        if not covered_ranges:
            if unmapped_table_count:
                logger.warning(
                    "semantic_chunking_only_unmapped_tables_accepted count={}",
                    unmapped_table_count,
                )
                return
            raise SemanticChunkingError("semantic chunking returned no mappable chunks")
        coverage_ratio = self._calculate_source_coverage(source_text, covered_ranges)
        if unmapped_count and coverage_ratio < 0.7:
            raise SemanticChunkingError("semantic chunking contains rewritten chunks")
        if coverage_ratio < 0.7:
            logger.warning(
                "semantic_chunking_low_coverage coverage={:.3f} action=preserve_source_gaps",
                coverage_ratio,
            )
        if unmapped_count:
            logger.warning(
                "semantic_chunking_continue_with_unmapped_chunks ignored={} accepted_tables={} coverage={:.3f}",
                unmapped_count,
                unmapped_table_count,
                coverage_ratio,
            )

    @staticmethod
    def _is_table_like_chunk(text: str) -> bool:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        table_lines = [line for line in lines if line.count("|") >= 2]
        if len(table_lines) >= 2:
            return True
        aligned_columns = [
            line for line in lines
            if len(re.split(r'\s{2,}|\t+', line)) >= 3
        ]
        return len(aligned_columns) >= 2

    @classmethod
    def _calculate_source_coverage(cls, source_text: str, covered_ranges: List[tuple[int, int]]) -> float:
        normalized_source = cls._normalize_for_match(
            cls._remove_source_noise(cls._remove_image_markdown_lines(source_text)),
            ignore_punctuation=True,
        )
        source_chars = len(normalized_source)
        if not source_chars:
            return 1.0

        merged_ranges = cls._merge_ranges(covered_ranges)
        covered_text = "\n".join(
            source_text[start:end + 1]
            for start, end in merged_ranges
            if isinstance(start, int) and isinstance(end, int) and start >= 0 and end >= start
        )
        covered_chars = len(cls._normalize_for_match(
            cls._remove_source_noise(cls._remove_image_markdown_lines(covered_text)),
            ignore_punctuation=True,
        ))
        return min(1.0, covered_chars / source_chars)

    @staticmethod
    def _merge_ranges(ranges: List[tuple[int, int]]) -> List[tuple[int, int]]:
        valid_ranges = sorted((start, end) for start, end in ranges if start >= 0 and end >= start)
        if not valid_ranges:
            return []
        merged = [valid_ranges[0]]
        for start, end in valid_ranges[1:]:
            last_start, last_end = merged[-1]
            if start <= last_end + 1:
                merged[-1] = (last_start, max(last_end, end))
            else:
                merged.append((start, end))
        return merged

    def _post_process(self, chunks: List[str]) -> List[str]:
        return [chunk.strip() for chunk in chunks if chunk.strip()]

    _image_line_re = re.compile(r'^\s*!\[[^\]]*\]\([^)]+\)\s*$')
    _image_markdown_re = re.compile(r'!\[[^\]]*\]\([^)]+\)')

    @classmethod
    def _remove_image_markdown_lines(cls, text: str) -> str:
        lines = []
        for line in text.splitlines():
            cleaned = cls._image_markdown_re.sub("", line).rstrip()
            if not cleaned.strip():
                if lines and lines[-1] != "":
                    lines.append("")
                continue
            lines.append(cleaned)
        return re.sub(r'\n{3,}', '\n\n', "\n".join(lines)).strip()

    @classmethod
    def _starts_with_structure_marker(cls, text: str) -> bool:
        stripped = text.lstrip()
        patterns = [
            r'^第[一二三四五六七八九十百千万\d]+[章节条]',
            r'^[（(][一二三四五六七八九十百千万\d]+[）)]',
            r'^[一二三四五六七八九十百千万\d]+[、.．]',
            r'^\d+(?:\.\d+)*[、.．）)]',
        ]
        return any(re.match(pattern, stripped) for pattern in patterns)

    @staticmethod
    def _first_line(text: str) -> str:
        for line in text.splitlines():
            line = line.strip()
            if line:
                return line
        return ""

    @classmethod
    def _extract_title_by_patterns(cls, text: str, patterns: List[str]) -> str:
        for pattern in patterns:
            match = re.search(pattern, text)
            if not match:
                continue
            title = match.group(1).strip()
            return re.split(r'[。！？!?；;]', title, maxsplit=1)[0].strip()
        return ""

    @classmethod
    def _extract_upper_title(cls, text: str) -> str:
        named_heading = cls._detect_named_heading(cls._first_line(text))
        if named_heading:
            return named_heading
        return cls._extract_title_by_patterns(
            text,
            [
                r'(?m)^\s*(第[一二三四五六七八九十百千万\d]+章[^\n]*)',
                r'(?m)^\s*(第[一二三四五六七八九十百千万\d]+节[^\n]*)',
                r'(?m)^\s*([一二三四五六七八九十百千万]+[、.．][^\n]*)',
                r'(?m)^\s*(\d+(?:\.\d+)*[、.．]?\s*[^\n]*)',
            ],
        )

    @classmethod
    def _extract_article_title(cls, text: str) -> str:
        return cls._extract_title_by_patterns(
            text,
            [r'(?m)^\s*(第[一二三四五六七八九十百千万\d]+条[^\n]*)'],
        )

    @classmethod
    def _extract_structure_title(cls, text: str) -> str:
        named_heading = cls._detect_named_heading(cls._first_line(text))
        if named_heading:
            return named_heading
        return cls._extract_title_by_patterns(
            text,
            [
                r'(?m)^\s*(第[一二三四五六七八九十百千万\d]+[章节条][^\n]*)',
                r'(?m)^\s*([一二三四五六七八九十百千万]+[、.．][^\n]*)',
                r'(?m)^\s*(\d+(?:\.\d+)*[、.．]?\s*[^\n]*)',
                r'(?m)^\s*([（(][一二三四五六七八九十百千万\d]+[）)][^\n]*)',
            ],
        )

    @staticmethod
    def _truncate_heading_title(title: str, max_length: int = 80) -> str:
        title = re.split(r'[。！？!?；;]', title.strip(), maxsplit=1)[0].strip()
        return title[:max_length].rstrip()

    @staticmethod
    def _is_sentence_like_line(line: str) -> bool:
        stripped = line.strip()
        return bool(re.search(r'[。！？!?；;]\s*$', stripped))

    @classmethod
    def _is_generic_heading_line(cls, title: str) -> bool:
        title = title.strip()
        if not title or len(title) > 80:
            return False
        return not cls._is_sentence_like_line(title)

    @classmethod
    def _detect_named_heading(cls, line: str) -> str:
        title = line.strip()
        if not title or len(title) > 40 or cls._is_sentence_like_line(title):
            return ""
        if re.match(r'^[第（(\d一二三四五六七八九十百千万]', title):
            return ""
        keywords = (
            "总则", "附则", "目的", "范围", "职责", "条件", "程序", "要求",
            "管理", "资格", "认定", "审核", "审批", "申请", "评审", "监督",
            "招生", "指导", "团队", "办法", "细则", "原则", "标准", "流程",
        )
        return title if any(keyword in title for keyword in keywords) else ""

    @staticmethod
    def _previous_non_space(text: str, index: int) -> str:
        for pos in range(index - 1, -1, -1):
            if not text[pos].isspace():
                return text[pos]
        return ""

    def _looks_like_mid_sentence_start(self, source_text: str, start: int, content: str) -> bool:
        if start <= 0 or self._starts_with_structure_marker(content):
            return False
        if "\n" in source_text[max(0, start - 2):start]:
            return False
        previous = self._previous_non_space(source_text, start)
        return previous not in {"", "。", "！", "？", "；", ";", "!", "?", "\n"}

    @classmethod
    def _find_nearest_boundary(cls, source_text: str, lower_bound: int, start: int) -> int:
        window = source_text[lower_bound:start]
        if not window:
            return start

        boundary_patterns = [
            r'(?m)^第[一二三四五六七八九十百千万\d]+[章节条][^\n]*',
            r'(?m)^[一二三四五六七八九十百千万]+[、.．][^\n]*',
            r'(?m)^\d+(?:\.\d+)*[、.．][^\n]*',
            r'(?m)^[（(][一二三四五六七八九十百千万\d]+[）)][^\n]*',
            r'(?m)^\d+[）)][^\n]*',
        ]
        candidates = []
        for pattern in boundary_patterns:
            candidates.extend(lower_bound + match.start() for match in re.finditer(pattern, window))
        paragraph_pos = window.rfind("\n\n")
        if paragraph_pos != -1:
            candidates.append(lower_bound + paragraph_pos + 2)
        sentence_positions = [window.rfind(mark) for mark in ("。", "！", "？", ";", "；", ".", "!", "?")]
        sentence_pos = max(sentence_positions)
        if sentence_pos != -1:
            candidates.append(lower_bound + sentence_pos + 1)
        candidates = [candidate for candidate in candidates if lower_bound <= candidate < start]
        return max(candidates) if candidates else start

    def _merge_small_chunks(self, chunks: List[str]) -> List[str]:
        result: List[str] = []
        buffer: List[str] = []
        for chunk in chunks:
            if len(chunk) < self.min_chunk_size:
                buffer.append(chunk)
                continue
            if buffer:
                buffer.append(chunk)
                result.append('\n\n'.join(buffer))
                buffer = []
            else:
                result.append(chunk)
        if buffer:
            if result:
                result[-1] = result[-1] + '\n\n' + '\n\n'.join(buffer)
            else:
                result.append('\n\n'.join(buffer))
        return result

    def _is_independent_clause_chunk(self, text: str) -> bool:
        stripped = text.strip()
        if len(stripped) >= self.small_chunk_merge_size:
            return True
        if not re.match(r'^第[一二三四五六七八九十百千万\d]+条', stripped):
            return False
        if not re.search(r'[。！？!?.]\s*$', stripped):
            return False
        critical_patterns = (
            "必须", "应当", "不得", "禁止", "严禁", "职责", "资格", "条件",
            "程序", "要求", "认定", "审核", "审批", "管理", "生效", "附则",
        )
        return any(pattern in stripped for pattern in critical_patterns)

    @staticmethod
    def _combine_documents(first: Document, second: Document) -> Document:
        metadata = copy.deepcopy(first.metadata)
        metadata['chunk_bboxes'] = ''
        if second.metadata.get('source_end') is not None:
            metadata['source_end'] = second.metadata.get('source_end')
        content = first.page_content.rstrip() + "\n\n" + second.page_content.lstrip()
        return Document(page_content=content.strip(), metadata=metadata)

    def _split_document_by_size(self, doc: Document, source_text: str = "") -> List[Document]:
        if len(doc.page_content) <= self.max_chunk_size:
            return [doc]

        result: List[Document] = []
        cursor = 0
        base_start = doc.metadata.get('source_start')
        for piece in self._split_large_text(doc.page_content, self.max_chunk_size):
            piece = piece.strip()
            if not piece:
                continue
            if result and len(piece) < self.small_chunk_merge_size:
                result[-1].page_content = result[-1].page_content.rstrip() + "\n\n" + piece
                result[-1].metadata['chunk_bboxes'] = ''
                if result[-1].metadata.get('source_end') is not None:
                    result[-1].metadata['source_end'] = result[-1].metadata['source_end'] + len(piece)
                continue
            metadata = copy.deepcopy(doc.metadata)
            local_pos = doc.page_content.find(piece, cursor)
            if isinstance(base_start, int) and local_pos != -1:
                metadata['source_start'] = base_start + local_pos
                metadata['source_end'] = base_start + local_pos + len(piece) - 1
                cursor = local_pos + len(piece)
            result.append(Document(page_content=piece, metadata=metadata))
        return result or [doc]

    def _merge_small_documents(
            self,
            documents: List[Document],
            source_text: str = "",
            heading_index: List[dict] | None = None,
    ) -> List[Document]:
        result: List[Document] = []
        pending_first: Document | None = None

        for doc in documents:
            content = doc.page_content.strip()
            if not content:
                continue
            is_small = len(content) < self.small_chunk_merge_size
            should_keep = self._is_independent_clause_chunk(content)

            if is_small and not should_keep:
                if result:
                    result[-1] = self._combine_documents(result[-1], doc)
                elif pending_first is None:
                    pending_first = doc
                else:
                    pending_first = self._combine_documents(pending_first, doc)
                continue

            if pending_first is not None:
                doc = self._combine_documents(pending_first, doc)
                pending_first = None
            result.append(doc)

        if pending_first is not None:
            if result:
                result[-1] = self._combine_documents(result[-1], pending_first)
            else:
                result.append(pending_first)

        split_result: List[Document] = []
        for doc in result:
            split_result.extend(self._split_document_by_size(doc, source_text))
        return split_result

    @staticmethod
    def _split_large_text(text: str, max_size: int) -> List[str]:
        sentence_parts = re.split(r'([。！？!?；;\n])', text)
        sentences: List[str] = []
        for i in range(0, len(sentence_parts), 2):
            sentence = sentence_parts[i]
            if i + 1 < len(sentence_parts):
                sentence += sentence_parts[i + 1]
            if sentence:
                sentences.append(sentence)

        result: List[str] = []
        current: List[str] = []
        current_size = 0
        for sentence in sentences or [text]:
            if len(sentence) > max_size:
                if current:
                    result.append(''.join(current).strip())
                    current = []
                    current_size = 0
                result.extend(sentence[i:i + max_size] for i in range(0, len(sentence), max_size))
                continue
            if current and current_size + len(sentence) > max_size:
                result.append(''.join(current).strip())
                current = [sentence]
                current_size = len(sentence)
            else:
                current.append(sentence)
                current_size += len(sentence)
        if current:
            result.append(''.join(current).strip())
        return [chunk for chunk in result if chunk]

    def _add_overlap(self, chunks: List[str]) -> List[str]:
        return chunks

    def _add_overlap_context(self, documents: List[Document], source_text: str = "") -> List[Document]:
        if not source_text or self.chunk_overlap <= 0:
            return documents

        result: List[Document] = []
        previous_doc: Document | None = None
        for doc in documents:
            metadata = copy.deepcopy(doc.metadata)
            if previous_doc is not None:
                overlap_context = self._build_overlap_context(previous_doc, doc, source_text)
                if overlap_context:
                    metadata['overlap_context'] = overlap_context
            result.append(Document(page_content=doc.page_content, metadata=metadata))
            previous_doc = doc
        return result

    def _build_overlap_context(self, previous_doc: Document, current_doc: Document, source_text: str) -> str:
        current_start = current_doc.metadata.get('source_start')
        previous_start = previous_doc.metadata.get('source_start')
        previous_end = previous_doc.metadata.get('source_end')
        if not all(isinstance(value, int) for value in (current_start, previous_start, previous_end)):
            return ""
        if current_start <= 0 or previous_end < previous_start:
            return ""
        if self._source_starts_with_article(source_text, current_start):
            return ""

        context_end = min(current_start, previous_end + 1)
        if context_end <= previous_start:
            return ""
        context_start = max(previous_start, context_end - self.chunk_overlap)
        context_start = self._expand_overlap_start_to_paragraph_start(source_text, previous_start, context_start)
        context = source_text[context_start:context_end].strip()
        if not context or context == current_doc.page_content.strip():
            return ""
        return context

    @classmethod
    def _source_starts_with_article(cls, source_text: str, source_start: int) -> bool:
        text = source_text[source_start:].lstrip()
        return bool(re.match(r'^(第[一二三四五六七八九十百千万\d]+条|绗[\w€浜屾]+鏉)', text))

    @staticmethod
    def _expand_overlap_start_to_paragraph_start(source_text: str, lower_bound: int, context_start: int) -> int:
        if context_start <= lower_bound:
            return context_start
        previous = source_text[context_start - 1]
        if previous.isspace() or previous in "。！？!?；;\n":
            return context_start

        window = source_text[lower_bound:context_start]
        paragraph_break = max(window.rfind("\n\n"), window.rfind("\r\n\r\n"))
        if paragraph_break != -1:
            return lower_bound + paragraph_break + (4 if window[paragraph_break:paragraph_break + 4] == "\r\n\r\n" else 2)

        line_break = max(window.rfind("\n"), window.rfind("\r"))
        if line_break != -1:
            return lower_bound + line_break + 1
        return lower_bound

    @staticmethod
    def _append_unique(items: List[str], item: str):
        item = item.strip()
        if item and item not in items:
            items.append(item)

    @classmethod
    def _prepend_title_context(cls, text: str, titles: List[str]) -> str:
        stripped = text.lstrip()
        prefix: List[str] = []
        for title in titles:
            title = title.strip()
            if not title or title in prefix:
                continue
            if stripped.startswith(title):
                continue
            prefix.append(title)
        if not prefix:
            return text
        return "\n".join(prefix) + "\n\n" + text

    def _add_title_context(self, documents: List[Document], source_text: str = "") -> List[Document]:
        result: List[Document] = []

        for doc in documents:
            text = doc.page_content.strip()
            metadata = copy.deepcopy(doc.metadata)
            title = self._find_parent_title_before_source_start(source_text, metadata.get('source_start'))
            titles = [title] if title else []
            if title:
                metadata['title_context'] = title
            new_doc = Document(
                page_content=self._prepend_title_context(text, titles),
                metadata=metadata,
            )
            result.append(new_doc)

        return result

    @classmethod
    def _find_parent_title_before_source_start(cls, source_text: str, source_start: Any) -> str:
        if not source_text or not isinstance(source_start, int) or source_start <= 0:
            return ""

        prefix = source_text[:source_start]
        best_title = ""
        best_end = -1
        for match in re.finditer(r'(?m)^[ \t]*(\S[^\r\n]{0,120})[ \t]*(?:\r?\n|$)', prefix):
            line = match.group(1).strip()
            if match.end() > source_start:
                continue
            title = cls._extract_structure_title_from_line(line)
            if title and match.end() > best_end:
                best_title = title
                best_end = match.end()
        return best_title

    @classmethod
    def _extract_structure_title_from_line(cls, line: str) -> str:
        title = line.strip()
        if not title:
            return ""
        if cls._looks_like_body_line(title):
            return ""
        structure_patterns = [
            r'^第[一二三四五六七八九十百千万\d]+[章节条][^\n。！？!?；;]*',
            r'^绗[\w€浜屼笁鍥涗簲鍏竷鍏節鍗佺櫨鍗冧竾\d]+[绔犺妭鏉][^\n銆傦紒锛??]*',
            r'^[一二三四五六七八九十百千万]+[、.．][^\n。！？!?；;]*',
            r'^[涓€浜屼笁鍥涗簲鍏竷鍏節鍗佺櫨鍗冧竾]+[銆?锛嶿][^\n銆傦紒锛??]*',
            r'^\d+(?:\.\d+)*[、.．)]\s*[^\n。！？!?；;]*',
            r'^[（(][一二三四五六七八九十百千万\d]+[）)][^\n。！？!?；;]*',
            r'^[锛?][涓€浜屼笁鍥涗簲鍏竷鍏節鍗佺櫨鍗冧竾\d]+[锛?][^\n銆傦紒锛??]*',
        ]
        for pattern in structure_patterns:
            match = re.match(pattern, title)
            if match:
                return cls._truncate_heading_title(match.group(0))
        return cls._detect_named_heading(title)

    @staticmethod
    def _looks_like_body_line(line: str) -> bool:
        body_patterns = (
            r'.*(应当|应该|必须|需要|可以|不得|禁止|包括|符合|满足|进行|作为|按照|依据|根据|由|向|在|对).*',
            r'.*(shall|must|should|may|include|includes|according to).*',
        )
        return any(re.match(pattern, line, flags=re.I) for pattern in body_patterns)

    def _create_documents(self, source_doc: Document, chunks: List[str]) -> List[Document]:
        documents: List[Document] = []
        cursor = 0
        source_text = source_doc.page_content
        for chunk in chunks:
            search_text = chunk
            start, end = self._find_chunk_range(source_text, search_text, cursor)
            if start != -1 and start > cursor:
                self._append_source_gap_documents(documents, source_doc.metadata, source_text, cursor, start - 1)
            if start != -1 and self._looks_like_mid_sentence_start(source_text, start, search_text):
                boundary = self._find_nearest_boundary(source_text, cursor, start)
                if boundary < start:
                    logger.info(
                        "semantic_chunk_boundary_extended old_start={} new_start={} head={}",
                        start,
                        boundary,
                        self._preview_text(source_text[boundary:end + 1]),
                    )
                    start = boundary
                else:
                    logger.warning(
                        "semantic_chunk_mid_sentence_start_unfixed start={} head={}",
                        start,
                        self._preview_text(search_text),
                    )
            if start != -1:
                cursor = max(cursor, end + 1)
            else:
                if self._is_table_like_chunk(search_text):
                    logger.warning(
                        "semantic_chunk_create_accept_unmapped_table head={} tail={}",
                        self._preview_text(search_text),
                        self._tail_text(search_text),
                    )
                    metadata = self._metadata_for_range(source_doc.metadata, source_text, -1, -1)
                    metadata['semantic_unmapped_table'] = True
                    for final_content in self._finalize_page_content(search_text):
                        documents.append(Document(page_content=final_content, metadata=copy.deepcopy(metadata)))
                    continue
                logger.warning(
                    "semantic_chunk_create_skip_unmapped head={} tail={}",
                    self._preview_text(search_text),
                    self._tail_text(search_text),
                )
                continue
            metadata = self._metadata_for_range(source_doc.metadata, source_text, start, end)
            page_content = source_text[start:end + 1] if start != -1 else search_text
            for final_content in self._finalize_page_content(page_content):
                documents.append(Document(page_content=final_content, metadata=copy.deepcopy(metadata)))
        if cursor < len(source_text):
            self._append_source_gap_documents(documents, source_doc.metadata, source_text, cursor, len(source_text) - 1)
        if not documents:
            raise SemanticChunkingError("semantic chunking returned no mappable documents")
        documents = self._merge_small_documents(documents, source_text)
        documents = self._add_title_context(documents, source_text)
        return self._add_overlap_context(documents, source_text)

    def _append_source_gap_documents(
            self,
            documents: List[Document],
            metadata: dict,
            source_text: str,
            start: int,
            end: int,
    ):
        gap_text = source_text[start:end + 1]
        if not self._is_meaningful_source_gap(gap_text):
            return
        gap_metadata = self._metadata_for_range(metadata, source_text, start, end)
        gap_metadata['semantic_gap_filled'] = True
        for final_content in self._finalize_page_content(gap_text):
            documents.append(Document(page_content=final_content, metadata=copy.deepcopy(gap_metadata)))

    @classmethod
    def _is_meaningful_source_gap(cls, text: str) -> bool:
        normalized = cls._normalize_for_match(
            cls._remove_source_noise(cls._remove_image_markdown_lines(text)),
            ignore_punctuation=True,
        )
        return len(normalized) >= 10

    def _finalize_page_content(self, page_content: str) -> List[str]:
        page_content = self._remove_image_markdown_lines(page_content)
        if not page_content:
            return []
        if len(page_content) <= self.max_chunk_size:
            return [page_content]
        result = []
        for piece in self._split_large_text(page_content, self.max_chunk_size):
            piece = self._remove_image_markdown_lines(piece)
            if piece:
                result.append(piece)
        return result

    @staticmethod
    def _metadata_for_range(metadata: dict, text: str, start: int, end: int) -> dict:
        new_metadata = copy.deepcopy(metadata)
        new_metadata['source_start'] = start if start >= 0 else None
        new_metadata['source_end'] = end if end >= 0 else None
        indexes = metadata.get('indexes', [])
        pages = metadata.get('pages', [])
        types = metadata.get('types', [])
        bboxes = metadata.get('bboxes', [])

        if start >= 0 and indexes and bboxes:
            try:
                searcher = IntervalSearch(indexes)
                norm_inter = searcher.find([start, end])
                new_metadata['chunk_bboxes'] = [
                    {'page': pages[i], 'bbox': bboxes[i]}
                    for i in range(norm_inter[0], norm_inter[1] + 1)
                ]
                if types:
                    new_metadata['chunk_type'] = Counter(types[i] for i in range(norm_inter[0], norm_inter[1] + 1)).most_common(1)[0][0]
                new_metadata['source'] = metadata.get('source', '')
            except Exception as exc:
                logger.warning("semantic_chunking_bbox_map_failed error={}", exc)
                new_metadata['chunk_bboxes'] = ''
        elif 'chunk_bboxes' not in new_metadata:
            new_metadata['chunk_bboxes'] = ''

        return new_metadata
