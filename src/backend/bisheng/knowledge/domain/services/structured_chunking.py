import copy
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable, List

from langchain.schema.document import Document
from loguru import logger

from bisheng_langchain.text_splitter import IntervalSearch


class StructuredChunkingError(Exception):
    pass


@dataclass
class StructureBlock:
    block_type: str
    text: str
    start: int
    end: int
    level: int = 0
    title: str = ""
    section_path: List[str] = field(default_factory=list)
    doc_title: str = ""
    sub_document: str = ""
    table_name: str = ""
    row_range: str = ""
    row_lines: List[tuple[str, int, int]] = field(default_factory=list)


class StructuredChunkingStrategy:
    min_chunk_size = 1200
    target_chunk_size = 2000
    max_chunk_size = 3000
    table_rows_per_chunk = 30
    overlap_size = 80
    max_reference_chars = 80000

    def __init__(self, boundary_llm: Any = None):
        self.boundary_llm = boundary_llm
        self._boundary_cache: dict[str, bool] = {}
        self._semantic_split_cache: dict[str, List[tuple[str, int, int]]] = {}
        self._semantic_reference_prefix_cache: dict[str, str] = {}

    def split_documents(self, documents: Iterable[Document]) -> List[Document]:
        result: List[Document] = []
        for doc in documents:
            result.extend(self._split_one_document(doc))
        if not result:
            raise StructuredChunkingError("structured chunking returned no chunks")
        return result

    async def async_split_documents(self, documents: Iterable[Document]) -> List[Document]:
        return self.split_documents(documents)

    def _split_one_document(self, doc: Document) -> List[Document]:
        blocks = self._parse_blocks(doc.page_content)
        if not blocks:
            raise StructuredChunkingError("structured chunking found no content blocks")
        self._apply_structure_context(blocks)
        chunks = self._build_chunks(blocks, doc)
        if not chunks:
            raise StructuredChunkingError("structured chunking generated no chunks")
        chunks = self._merge_small_text_documents(chunks, doc)
        return self._add_overlap_context(chunks)

    def _parse_blocks(self, text: str) -> List[StructureBlock]:
        lines = self._line_items(text)
        blocks: List[StructureBlock] = []
        pending_table_title = ""
        pending_table_title_start = -1
        index = 0
        while index < len(lines):
            line, start, end = lines[index]
            stripped = line.strip()
            if self._is_noise_line(stripped):
                index += 1
                continue

            table_title = self._extract_table_title(stripped)
            if table_title:
                pending_table_title = table_title
                pending_table_title_start = start
                blocks.append(StructureBlock("table_title", stripped, start, end, level=4, title=table_title))
                index += 1
                continue

            if self._is_markdown_table_line(stripped):
                table_lines: List[tuple[str, int, int]] = []
                table_start = pending_table_title_start if pending_table_title_start >= 0 else start
                while index < len(lines) and self._is_markdown_table_line(lines[index][0].strip()):
                    table_lines.append(lines[index])
                    index += 1
                note_lines: List[tuple[str, int, int]] = []
                while index < len(lines):
                    next_line, next_start, next_end = lines[index]
                    next_stripped = next_line.strip()
                    if not next_stripped:
                        index += 1
                        continue
                    if self._detect_heading(next_stripped) or self._is_markdown_table_line(next_stripped):
                        break
                    if not note_lines and not self._is_note_start(next_stripped):
                        break
                    note_lines.append((next_line, next_start, next_end))
                    index += 1
                table_text = self._format_table_block(pending_table_title, table_lines, note_lines)
                table_end = (note_lines or table_lines)[-1][2]
                row_count = self._table_data_row_count(table_lines)
                block_type = "catalog" if row_count > 40 or self._is_catalog_table(pending_table_title) else "table"
                blocks.append(
                    StructureBlock(
                        block_type,
                        table_text,
                        table_start,
                        table_end,
                        table_name=pending_table_title,
                        row_lines=table_lines,
                    )
                )
                pending_table_title = ""
                pending_table_title_start = -1
                continue

            heading = self._detect_heading(stripped)
            if heading:
                level, block_type, title = heading
                blocks.append(StructureBlock(block_type, stripped, start, end, level=level, title=title))
                pending_table_title = ""
                pending_table_title_start = -1
                index += 1
                continue

            para_lines = [(line, start, end)]
            index += 1
            while index < len(lines):
                next_line, next_start, next_end = lines[index]
                next_stripped = next_line.strip()
                if self._is_noise_line(next_stripped):
                    index += 1
                    continue
                if (
                        self._detect_heading(next_stripped)
                        or self._extract_table_title(next_stripped)
                        or self._is_markdown_table_line(next_stripped)
                ):
                    break
                para_lines.append((next_line, next_start, next_end))
                index += 1
            para_text = "\n".join(one[0].strip() for one in para_lines if one[0].strip()).strip()
            if para_text:
                blocks.append(
                    StructureBlock(
                        self._paragraph_block_type(para_text),
                        para_text,
                        para_lines[0][1],
                        para_lines[-1][2],
                    )
                )
        return blocks

    @staticmethod
    def _line_items(text: str) -> List[tuple[str, int, int]]:
        items = []
        cursor = 0
        for raw_line in text.splitlines(keepends=True):
            line = raw_line.rstrip("\r\n")
            start = cursor
            cursor += len(raw_line)
            end = cursor - 1
            items.append((line, start, end))
        if text and not text.endswith(("\n", "\r")) and (not items or items[-1][2] != len(text) - 1):
            items.append((text[cursor:], cursor, len(text) - 1))
        return items

    @staticmethod
    def _is_noise_line(line: str) -> bool:
        stripped = re.sub(r"\s+", "", line.strip())
        if not stripped:
            return True
        patterns = [
            r"^第\d+页共\d+页$",
            r"^\d{1,3}$",
            r"^\d+/\d+$",
            r"^-\d+-$",
            r"^目录$",
            r"^[·.]{3,}$",
        ]
        return any(re.match(pattern, stripped) for pattern in patterns)

    @staticmethod
    def _is_markdown_table_line(line: str) -> bool:
        stripped = line.strip()
        return stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 3

    @staticmethod
    def _extract_table_title(line: str) -> str:
        match = re.match(r"^(表\s*[\d一二三四五六七八九十]+(?:[.-]\d+)?[：:、.\s]?.*)$", line)
        return match.group(1).strip() if match else ""

    @classmethod
    def _detect_heading(cls, line: str) -> tuple[int, str, str] | None:
        if cls._looks_like_body_sentence(line):
            return None
        appendix = re.match(r"^((?:附件|附录|附表)\s*[A-Za-z\d一二三四五六七八九十]*[：:、.\s]?.*)$", line, flags=re.I)
        if appendix:
            return 1, "appendix_title", appendix.group(1).strip()
        chapter = re.match(r"^(第[一二三四五六七八九十百千万\d]+章\s*.*)$", line)
        if chapter:
            return 1, "heading", chapter.group(1).strip()
        section = re.match(r"^(第[一二三四五六七八九十百千万\d]+节\s*.*)$", line)
        if section:
            return 2, "heading", section.group(1).strip()
        article = re.match(r"^(第[一二三四五六七八九十百千万\d]+条\s*.*)$", line)
        if article:
            return 3, "heading", article.group(1).strip()
        decimal = re.match(r"^(\d+(?:\.\d+)+[、.．\s]+.+)$", line)
        if decimal:
            return min(3, decimal.group(1).split()[0].count(".") + 1), "heading", decimal.group(1).strip()
        number = re.match(r"^([一二三四五六七八九十]+[、.．]\s*.+)$", line)
        if number:
            return 1, "heading", number.group(1).strip()
        bracket = re.match(r"^([（(][一二三四五六七八九十\d]+[）)]\s*.+)$", line)
        if bracket and cls._looks_like_short_heading(line):
            return 2, "heading", bracket.group(1).strip()
        item = re.match(r"^(\d+[、.．)]\s*.+)$", line)
        if item and len(line) <= 80:
            return 3, "heading", item.group(1).strip()
        return None

    @staticmethod
    def _looks_like_body_sentence(line: str) -> bool:
        if re.search(r"[。！？!?；;]\s*$", line):
            return True
        return bool(re.search(r"(应当|应该|必须|需要|可以|不得|包括|符合|满足|按照|根据|负责|进行)", line))

    @staticmethod
    def _looks_like_short_heading(line: str) -> bool:
        if len(line) > 40:
            return False
        if re.search(r"[。！？!?；;]\s*$", line):
            return False
        return not bool(re.search(r"(发表|均为|除上述|以下|列入|有关|论文|期刊|作为|属于|包括)", line))

    @staticmethod
    def _paragraph_block_type(text: str) -> str:
        stripped = text.strip()
        if re.match(r"^[（(][一二三四五六七八九十\d]+[）)]", stripped):
            return "clause"
        if re.match(r"^\d+[、.．)]", stripped):
            return "list_item"
        if re.match(r"^(注|说明|备注)[：:]", stripped):
            return "table_note"
        return "paragraph"

    @staticmethod
    def _is_note_start(line: str) -> bool:
        return bool(re.match(r"^(注|说明|备注)[：:：]?", line))

    def _format_table_block(
            self,
            table_name: str,
            table_lines: List[tuple[str, int, int]],
            note_lines: List[tuple[str, int, int]],
    ) -> str:
        normalized_table = self._normalize_markdown_table([line for line, _, _ in table_lines])
        parts = []
        if table_name:
            parts.append(table_name)
        parts.append("\n".join(normalized_table))
        if note_lines:
            parts.append("\n".join(line.strip() for line, _, _ in note_lines if line.strip()))
        return "\n\n".join(part for part in parts if part.strip()).strip()

    @staticmethod
    def _split_table_row(line: str) -> List[str]:
        return [cell.strip() for cell in line.strip().strip("|").split("|")]

    @classmethod
    def _normalize_markdown_table(cls, lines: List[str]) -> List[str]:
        if len(lines) <= 2:
            return lines
        result = lines[:2]
        previous_cells: List[str] = []
        for line in lines[2:]:
            cells = cls._split_table_row(line)
            if previous_cells and len(cells) == len(previous_cells):
                for index, cell in enumerate(cells):
                    if not cell and previous_cells[index]:
                        cells[index] = previous_cells[index]
            if any(cells):
                previous_cells = cells
            result.append("| " + " | ".join(cells) + " |")
        return result

    @classmethod
    def _table_data_row_count(cls, lines: List[tuple[str, int, int]]) -> int:
        return max(0, len([line for line, _, _ in lines if cls._is_markdown_table_line(line)]) - 2)

    @staticmethod
    def _is_catalog_table(table_name: str) -> bool:
        return bool(re.search(r"(目录|名单|期刊|刊物|出版社|标准)", table_name or ""))

    def _apply_structure_context(self, blocks: List[StructureBlock]):
        doc_title = ""
        section_stack: List[tuple[int, str]] = []
        sub_document = "正文"
        for block in blocks:
            if not doc_title and block.block_type in {"heading", "appendix_title"}:
                doc_title = block.title
            if block.block_type == "appendix_title":
                section_stack = [(1, block.title)]
                sub_document = block.title
            elif block.block_type in {"heading", "table_title"}:
                section_stack = [item for item in section_stack if item[0] < block.level]
                section_stack.append((block.level, block.title))
            block.doc_title = doc_title or ""
            block.sub_document = sub_document
            block.section_path = [title for _, title in section_stack]
            if block.block_type == "table" and not block.table_name:
                block.table_name = self._nearest_table_title(blocks, block)

    @staticmethod
    def _nearest_table_title(blocks: List[StructureBlock], table_block: StructureBlock) -> str:
        try:
            index = blocks.index(table_block)
        except ValueError:
            return ""
        for block in reversed(blocks[:index]):
            if block.block_type == "table_title":
                return block.title
            if block.block_type in {"heading", "appendix_title"}:
                break
        return ""

    def _build_chunks(self, blocks: List[StructureBlock], source_doc: Document) -> List[Document]:
        chunks: List[Document] = []
        buffer: List[StructureBlock] = []

        def flush_buffer():
            nonlocal buffer
            if not buffer:
                return
            chunks.extend(self._build_text_documents(buffer, source_doc))
            buffer = []

        for block in blocks:
            if block.block_type in {"heading", "appendix_title", "table_title"}:
                flush_buffer()
                continue
            if block.block_type in {"table", "catalog"}:
                flush_buffer()
                chunks.extend(self._build_table_documents(block, source_doc))
                continue
            if buffer and self._context_key(buffer[-1]) != self._context_key(block):
                flush_buffer()
            buffer.append(block)
            if sum(len(one.text) for one in buffer) >= self.target_chunk_size:
                flush_buffer()
        flush_buffer()
        return chunks

    @staticmethod
    def _context_key(block: StructureBlock) -> tuple:
        return tuple(block.section_path), block.sub_document

    def _build_text_documents(self, blocks: List[StructureBlock], source_doc: Document) -> List[Document]:
        content = "\n\n".join(block.text.strip() for block in blocks if block.text.strip()).strip()
        if not content:
            return []
        result = []
        start = min(block.start for block in blocks)
        end = max(block.end for block in blocks)
        base_block = blocks[0]
        if len(content) <= self.max_chunk_size:
            metadata = self._metadata_for_range(source_doc.metadata, source_doc.page_content, start, end)
            self._apply_common_metadata(metadata, base_block, "appendix" if base_block.sub_document != "正文" else "text")
            metadata["parent_start"] = start
            metadata["parent_end"] = end
            self._apply_quality(metadata, content)
            return [Document(page_content=self._build_display_text(content, metadata), metadata=metadata)]
        pieces = self._split_content_semantically_or_locally(content, start, base_block, source_doc.page_content)
        for piece, piece_start, piece_end in pieces:
            metadata = self._metadata_for_range(source_doc.metadata, source_doc.page_content, piece_start, piece_end)
            self._apply_common_metadata(metadata, base_block, "appendix" if base_block.sub_document != "正文" else "text")
            metadata["parent_start"] = start
            metadata["parent_end"] = end
            self._apply_quality(metadata, piece)
            result.append(Document(page_content=self._build_display_text(piece, metadata), metadata=metadata))
        if result and result[-1].metadata.get("source_end", -1) < end:
            result[-1].metadata["parent_end"] = end
        return result

    def _split_content_semantically_or_locally(
            self,
            content: str,
            source_start: int,
            block: StructureBlock,
            full_reference: str,
    ) -> List[tuple[str, int, int]]:
        if self.boundary_llm and len(content) > self.max_chunk_size:
            try:
                return self._split_content_with_llm(content, source_start, block, full_reference)
            except Exception as exc:
                logger.warning("structured_semantic_refine_failed fallback=local error={}", exc)
        return self._split_content_with_offsets(content, source_start)

    def _split_content_with_llm(
            self,
            content: str,
            source_start: int,
            block: StructureBlock,
            full_reference: str,
    ) -> List[tuple[str, int, int]]:
        prompt = self._build_semantic_split_prompt(content, block, full_reference)
        cache_key = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        if cache_key in self._semantic_split_cache:
            return self._semantic_split_cache[cache_key]
        response = self.boundary_llm.invoke(prompt)
        chunks = self._parse_semantic_split_response(getattr(response, "content", response))
        pieces = self._map_semantic_chunks_to_offsets(content, source_start, chunks)
        if not pieces:
            raise ValueError("semantic refine returned no chunks")
        self._semantic_split_cache[cache_key] = pieces
        return pieces

    def _build_semantic_split_prompt(self, content: str, block: StructureBlock, full_reference: str) -> str:
        context = {
            "doc_title": block.doc_title,
            "sub_document": block.sub_document,
            "section_path": " > ".join(block.section_path),
            "chunk_type": "appendix" if block.sub_document != "正文" else "text",
            "max_chunk_size": self.max_chunk_size,
        }
        return (
            self._semantic_reference_prefix(full_reference)
            + "\n\n"
            "你是 RAG 文档切分边界微调器。输入文本已经由结构规则确认属于同一章节/同一附件，"
            "你只能在这个范围内按语义边界拆分。\n"
            "硬性规则：\n"
            "1. 只能复制原文，不允许改写、总结、补充、删除。\n"
            "2. 不允许跨章节、跨表格、跨附件；如果发现标题或表格边界，仍按原文顺序保留在本章节内。\n"
            f"3. 每个 chunk 尽量不超过 {self.max_chunk_size} 字符，必须从完整句子、完整段落或完整编号项开始。\n"
            "4. 返回严格 JSON，不要解释，不要 markdown 代码块。\n"
            '{"chunks":[{"content":"原文片段1"},{"content":"原文片段2"}]}\n'
            f"metadata={json.dumps(context, ensure_ascii=False)}\n"
            f"【待拆分文本】\n{content}"
        )

    def _semantic_reference_prefix(self, full_reference: str) -> str:
        trimmed_reference = full_reference[:self.max_reference_chars]
        reference_hash = hashlib.sha256(trimmed_reference.encode("utf-8")).hexdigest()
        if reference_hash not in self._semantic_reference_prefix_cache:
            self._semantic_reference_prefix_cache[reference_hash] = (
                "以下是全文参考，只用于判断待拆分片段在全文中的上下文、标题归属和边界位置；"
                "不要从全文参考中抽取不属于待拆分片段的内容。\n"
                "【全文参考开始】\n"
                f"{trimmed_reference}\n"
                "【全文参考结束】"
            )
        return self._semantic_reference_prefix_cache[reference_hash]

    @staticmethod
    def _parse_semantic_split_response(response: Any) -> List[str]:
        text = str(response).strip()
        fence = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S | re.I)
        if fence:
            text = fence.group(1).strip()
        match = re.search(r"\{.*\}", text, flags=re.S)
        if match:
            text = match.group(0)
        payload = json.loads(text)
        chunks = payload.get("chunks") if isinstance(payload, dict) else None
        if not isinstance(chunks, list):
            raise ValueError("semantic refine response missing chunks")
        result = []
        for chunk in chunks:
            content = chunk.get("content") if isinstance(chunk, dict) else chunk
            if isinstance(content, str) and content.strip():
                result.append(content.strip())
        if not result:
            raise ValueError("semantic refine response empty chunks")
        return result

    @staticmethod
    def _map_semantic_chunks_to_offsets(
            source_content: str,
            source_start: int,
            chunks: List[str],
    ) -> List[tuple[str, int, int]]:
        pieces = []
        cursor = 0
        for chunk in chunks:
            position = source_content.find(chunk, cursor)
            if position < 0:
                raise ValueError("semantic refine chunk cannot map back to source")
            pieces.append((chunk, source_start + position, source_start + position + len(chunk) - 1))
            cursor = position + len(chunk)
        return pieces

    def _build_table_documents(self, block: StructureBlock, source_doc: Document) -> List[Document]:
        table_lines = [line for line, _, _ in block.row_lines]
        if block.block_type == "catalog" and len(table_lines) > self.table_rows_per_chunk + 2:
            return self._build_catalog_documents(block, source_doc)
        metadata = self._metadata_for_range(source_doc.metadata, source_doc.page_content, block.start, block.end)
        self._apply_common_metadata(metadata, block, block.block_type)
        metadata["table_name"] = block.table_name
        self._apply_quality(metadata, block.text)
        return [Document(page_content=self._build_display_text(block.text, metadata), metadata=metadata)]

    def _build_catalog_documents(self, block: StructureBlock, source_doc: Document) -> List[Document]:
        lines = block.row_lines
        header = lines[:2]
        data_rows = lines[2:]
        result = []
        for offset in range(0, len(data_rows), self.table_rows_per_chunk):
            rows = data_rows[offset:offset + self.table_rows_per_chunk]
            row_start = offset + 1
            row_end = offset + len(rows)
            table_text = self._format_table_block(block.table_name, header + rows, [])
            start = min((header + rows)[0][1], rows[0][1])
            end = rows[-1][2]
            metadata = self._metadata_for_range(source_doc.metadata, source_doc.page_content, start, end)
            self._apply_common_metadata(metadata, block, "catalog")
            metadata["table_name"] = block.table_name
            metadata["row_range"] = f"{row_start}-{row_end}"
            self._apply_quality(metadata, table_text)
            result.append(Document(page_content=self._build_display_text(table_text, metadata), metadata=metadata))
        return result

    def _split_content_with_offsets(self, content: str, source_start: int) -> List[tuple[str, int, int]]:
        if len(content) <= self.max_chunk_size:
            return [(content, source_start, source_start + len(content) - 1)]
        pieces = []
        cursor = 0
        while cursor < len(content):
            end = min(len(content), cursor + self.max_chunk_size)
            if end < len(content):
                boundary = max(content.rfind("\n\n", cursor, end), content.rfind("。", cursor, end))
                if boundary > cursor + self.min_chunk_size:
                    end = boundary + 1
            piece = content[cursor:end].strip()
            if piece:
                leading = len(content[cursor:end]) - len(content[cursor:end].lstrip())
                piece_start = source_start + cursor + leading
                pieces.append((piece, piece_start, piece_start + len(piece) - 1))
            cursor = end
        return pieces

    @staticmethod
    def _apply_common_metadata(metadata: dict, block: StructureBlock, chunk_type: str):
        section_path = " > ".join(block.section_path)
        metadata["doc_title"] = block.doc_title
        metadata["sub_document"] = block.sub_document
        metadata["section_path"] = section_path
        metadata["chunk_type"] = chunk_type
        metadata["parent_start"] = block.start
        metadata["parent_end"] = block.end
        if block.table_name:
            metadata["table_name"] = block.table_name
        if block.row_range:
            metadata["row_range"] = block.row_range

    def _apply_quality(self, metadata: dict, content: str):
        flags = self._quality_flags(metadata, content)
        score = 100
        penalties = {
            "missing_section_path": 15,
            "dirty_table_prefix": 25,
            "table_context_missing": 20,
            "mixed_major_sections": 30,
            "source_range_abnormal": 20,
            "mid_sentence_start": 15,
            "too_long_mixed_topic": 20,
        }
        for flag in flags:
            score -= penalties.get(flag, 0)
        metadata["quality_flags"] = ",".join(flags)
        metadata["quality_score"] = max(0, score)

    def _quality_flags(self, metadata: dict, content: str) -> List[str]:
        flags = []
        chunk_type = metadata.get("chunk_type", "")
        if not metadata.get("section_path"):
            flags.append("missing_section_path")
        first_line = next((line.strip() for line in content.splitlines() if line.strip()), "")
        if chunk_type not in {"table", "catalog"} and self._is_markdown_table_line(first_line):
            flags.append("dirty_table_prefix")
        if chunk_type in {"table", "catalog"} and (not metadata.get("table_name") or "|" not in content):
            flags.append("table_context_missing")
        if len(re.findall(r"(?m)^[一二三四五六七八九十]+[、.．]", content)) > 1 or len(re.findall(r"(?m)^附件", content)) > 1:
            flags.append("mixed_major_sections")
        source_start = metadata.get("source_start")
        source_end = metadata.get("source_end")
        if isinstance(source_start, int) and isinstance(source_end, int):
            if source_start < 0 or source_end < source_start or source_end - source_start > len(content) * 5 + 500:
                flags.append("source_range_abnormal")
        if self._looks_like_mid_sentence_start(first_line):
            flags.append("mid_sentence_start")
        if len(content) > self.max_chunk_size and len(set(re.findall(r"(?m)^[一二三四五六七八九十]+[、.．]", content))) > 1:
            flags.append("too_long_mixed_topic")
        return flags

    @staticmethod
    def _looks_like_mid_sentence_start(text: str) -> bool:
        if not text:
            return False
        if re.match(r"^(第|[一二三四五六七八九十]+[、.．]|[（(]|\d+[、.．)]|表|附件|附录)", text):
            return False
        return bool(re.match(r"^[A-Za-z0-9）)]|^[，。、；：:]", text))

    @staticmethod
    def _build_display_text(content: str, metadata: dict) -> str:
        parts = []
        if metadata.get("doc_title"):
            parts.append(f"【文档】{metadata['doc_title']}")
        if metadata.get("sub_document") and metadata.get("sub_document") != "正文":
            parts.append(f"【附件】{metadata['sub_document']}")
        if metadata.get("section_path"):
            parts.append(f"【章节】{metadata['section_path']}")
        if metadata.get("table_name"):
            parts.append(f"【表格】{metadata['table_name']}")
        if metadata.get("row_range"):
            parts.append(f"【行范围】{metadata['row_range']}")
        parts.append(content)
        return "\n".join(parts).strip()

    def _merge_small_text_documents(self, documents: List[Document], source_doc: Document) -> List[Document]:
        if not documents:
            return documents
        merged: List[Document] = []
        for doc in documents:
            if (
                    merged
                    and self._is_short_merge_candidate(merged[-1], doc)
                    and self._can_merge_documents(merged[-1], doc)
            ):
                merged[-1] = self._combine_documents(merged[-1], doc, source_doc)
            else:
                merged.append(doc)

        index = 0
        while index < len(merged) - 1:
            current = merged[index]
            nxt = merged[index + 1]
            if (
                    self._is_short_document(current)
                    and self._is_short_merge_candidate(current, nxt)
                    and self._can_merge_documents(current, nxt)
            ):
                merged[index] = self._combine_documents(current, nxt, source_doc)
                del merged[index + 1]
                continue
            index += 1
        return merged

    def _is_short_merge_candidate(self, first: Document, second: Document) -> bool:
        if not (self._is_mergeable_text_type(first) and self._is_mergeable_text_type(second)):
            return False
        if not (self._is_short_document(first) or self._is_short_document(second)):
            return False
        merged_content_len = len(self._strip_display_headers(first.page_content)) + len(self._strip_display_headers(second.page_content))
        return merged_content_len <= self.max_chunk_size

    def _is_short_document(self, document: Document) -> bool:
        return len(self._strip_display_headers(document.page_content)) < self.min_chunk_size

    @staticmethod
    def _is_mergeable_text_type(document: Document) -> bool:
        return document.metadata.get("chunk_type") in {"text", "appendix"}

    def _can_merge_documents(self, first: Document, second: Document) -> bool:
        if not self._passes_hard_merge_rules(first, second):
            return False
        if self._needs_llm_boundary_check(first, second):
            return self._llm_allows_merge(first, second)
        return True

    def _passes_hard_merge_rules(self, first: Document, second: Document) -> bool:
        first_meta = first.metadata
        second_meta = second.metadata
        if first_meta.get("section_path") != second_meta.get("section_path"):
            return False
        if first_meta.get("sub_document") != second_meta.get("sub_document"):
            return False
        if first_meta.get("chunk_type") != second_meta.get("chunk_type"):
            return False
        if not (self._is_mergeable_text_type(first) and self._is_mergeable_text_type(second)):
            return False
        first_end = first_meta.get("source_end")
        second_start = second_meta.get("source_start")
        if not isinstance(first_end, int) or not isinstance(second_start, int) or second_start <= first_end:
            return False
        second_body = self._strip_display_headers(second.page_content)
        if self._starts_with_strong_boundary(second_body):
            return False
        return True

    @staticmethod
    def _starts_with_strong_boundary(text: str) -> bool:
        first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
        return bool(
            re.match(r"^(第[一二三四五六七八九十百千万\d]+[章节条]|[一二三四五六七八九十]+[、.．]|附件|附录|附表|表\s*\d+)", first_line)
        )

    def _needs_llm_boundary_check(self, first: Document, second: Document) -> bool:
        second_body = self._strip_display_headers(second.page_content)
        first_body = self._strip_display_headers(first.page_content)
        second_start_line = next((line.strip() for line in second_body.splitlines() if line.strip()), "")
        if re.match(r"^[（(]\d+[）)]", second_start_line):
            return True
        source_gap = second.metadata.get("source_start", 0) - first.metadata.get("source_end", 0)
        if isinstance(source_gap, int) and source_gap > max(200, len(first_body) + len(second_body)):
            return True
        return False

    def _llm_allows_merge(self, first: Document, second: Document) -> bool:
        if not self.boundary_llm:
            return False
        prompt = self._build_boundary_prompt(first, second)
        cache_key = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        if cache_key in self._boundary_cache:
            return self._boundary_cache[cache_key]
        try:
            response = self.boundary_llm.invoke(prompt)
            payload = self._parse_boundary_response(getattr(response, "content", response))
            allowed = bool(payload.get("can_merge") is True)
        except Exception as exc:
            logger.warning("structured_boundary_llm_failed error={}", exc)
            allowed = False
        self._boundary_cache[cache_key] = allowed
        return allowed

    def _build_boundary_prompt(self, first: Document, second: Document) -> str:
        first_body = self._strip_display_headers(first.page_content)
        second_body = self._strip_display_headers(second.page_content)
        metadata = {
            "previous": {
                "section_path": first.metadata.get("section_path", ""),
                "sub_document": first.metadata.get("sub_document", ""),
                "chunk_type": first.metadata.get("chunk_type", ""),
                "source_start": first.metadata.get("source_start"),
                "source_end": first.metadata.get("source_end"),
            },
            "next": {
                "section_path": second.metadata.get("section_path", ""),
                "sub_document": second.metadata.get("sub_document", ""),
                "chunk_type": second.metadata.get("chunk_type", ""),
                "source_start": second.metadata.get("source_start"),
                "source_end": second.metadata.get("source_end"),
            },
        }
        return (
            "你只判断两个 RAG chunk 是否可以合并，不要改写内容，不要生成 chunk。\n"
            "判断标准：是否属于同一章节/条款/附件；是否把表格尾行带入正文；"
            "是否把上一节说明带到下一节；是否把附件和正文混合；"
            "是否只是同一说明项被 PDF 换页或 OCR 断开。\n"
            '只输出严格 JSON：{"can_merge": true/false, "reason": "...", "risk_flags": []}\n'
            f"metadata={json.dumps(metadata, ensure_ascii=False)}\n"
            f"前 chunk 后 300 字：{first_body[-300:]}\n"
            f"后 chunk 前 300 字：{second_body[:300]}"
        )

    @staticmethod
    def _parse_boundary_response(response: Any) -> dict:
        text = str(response).strip()
        fence = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S | re.I)
        if fence:
            text = fence.group(1).strip()
        match = re.search(r"\{.*\}", text, flags=re.S)
        if match:
            text = match.group(0)
        payload = json.loads(text)
        if not isinstance(payload, dict) or not isinstance(payload.get("can_merge"), bool):
            raise ValueError("invalid boundary response")
        if "risk_flags" in payload and not isinstance(payload["risk_flags"], list):
            raise ValueError("invalid boundary risk_flags")
        return payload

    def _combine_documents(self, first: Document, second: Document, source_doc: Document) -> Document:
        first_body = self._strip_display_headers(first.page_content)
        second_body = self._strip_display_headers(second.page_content)
        content = "\n\n".join(part for part in [first_body, second_body] if part.strip()).strip()
        source_start = min(first.metadata.get("source_start", -1), second.metadata.get("source_start", -1))
        source_end = max(first.metadata.get("source_end", -1), second.metadata.get("source_end", -1))
        metadata = self._metadata_for_range(source_doc.metadata, source_doc.page_content, source_start, source_end)
        for key in [
                "doc_title",
                "sub_document",
                "section_path",
                "chunk_type",
                "table_name",
                "row_range",
        ]:
            if first.metadata.get(key):
                metadata[key] = first.metadata.get(key)
        metadata["parent_start"] = min(
            first.metadata.get("parent_start", first.metadata.get("source_start", source_start)),
            second.metadata.get("parent_start", second.metadata.get("source_start", source_start)),
        )
        metadata["parent_end"] = max(
            first.metadata.get("parent_end", first.metadata.get("source_end", source_end)),
            second.metadata.get("parent_end", second.metadata.get("source_end", source_end)),
        )
        self._apply_quality(metadata, content)
        return Document(page_content=self._build_display_text(content, metadata), metadata=metadata)

    @staticmethod
    def _strip_display_headers(content: str) -> str:
        lines = []
        for line in content.splitlines():
            if re.match(r"^【(?:文档|附件|章节|表格|行范围)】", line.strip()):
                continue
            lines.append(line)
        return "\n".join(lines).strip()

    def _add_overlap_context(self, documents: List[Document]) -> List[Document]:
        result = []
        previous: Document | None = None
        for doc in documents:
            metadata = copy.deepcopy(doc.metadata)
            if previous and self._allow_overlap(previous, doc):
                context = previous.page_content[-self.overlap_size:].strip()
                if context:
                    metadata["overlap_context"] = context
            result.append(Document(page_content=doc.page_content, metadata=metadata))
            previous = result[-1]
        return result

    @staticmethod
    def _allow_overlap(previous: Document, current: Document) -> bool:
        return (
            previous.metadata.get("section_path") == current.metadata.get("section_path")
            and previous.metadata.get("sub_document") == current.metadata.get("sub_document")
            and previous.metadata.get("chunk_type") == current.metadata.get("chunk_type") == "text"
        )

    @staticmethod
    def _metadata_for_range(metadata: dict, text: str, start: int, end: int) -> dict:
        new_metadata = copy.deepcopy(metadata)
        new_metadata["source_start"] = start if start >= 0 else -1
        new_metadata["source_end"] = end if end >= 0 else -1
        indexes = metadata.get("indexes", [])
        pages = metadata.get("pages", [])
        types = metadata.get("types", [])
        bboxes = metadata.get("bboxes", [])
        if start >= 0 and indexes and bboxes:
            try:
                searcher = IntervalSearch(indexes)
                norm_inter = searcher.find([start, end])
                new_metadata["chunk_bboxes"] = [
                    {"page": pages[i], "bbox": bboxes[i]}
                    for i in range(norm_inter[0], norm_inter[1] + 1)
                ]
                page_values = [pages[i] for i in range(norm_inter[0], norm_inter[1] + 1)]
                if page_values:
                    new_metadata["page_start"] = min(page_values)
                    new_metadata["page_end"] = max(page_values)
                if types:
                    new_metadata["chunk_type"] = Counter(types[i] for i in range(norm_inter[0], norm_inter[1] + 1)).most_common(1)[0][0]
                new_metadata["source"] = metadata.get("source", "")
            except Exception as exc:
                logger.warning("structured_chunking_bbox_map_failed error={}", exc)
                new_metadata["chunk_bboxes"] = ""
        elif "chunk_bboxes" not in new_metadata:
            new_metadata["chunk_bboxes"] = ""
        return new_metadata
