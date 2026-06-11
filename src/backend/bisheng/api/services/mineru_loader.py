import asyncio
import base64
import json
import os
import re
import tempfile
from html.parser import HTMLParser
from typing import Any, Dict, Iterable, List, Tuple
from uuid import uuid4

import requests
from langchain_community.docstore.document import Document
from loguru import logger

from bisheng.common.errcode.knowledge import KnowledgeFileEmptyError

TABLE_CAPTION_KEYS = ('table_caption', 'table_title', 'caption', 'title')
TABLE_NOTE_KEYS = (
    'table_footnote',
    'table_note',
    'table_notes',
    'footnote',
    'footnotes',
    'note',
    'notes',
    'remark',
    'remarks',
    'annotation',
    'annotations',
)


class TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.grid = {}
        self.current_r = 0
        self.current_c = 0
        self.in_cell = False
        self.cell_content = []
        self.rowspan = 1
        self.colspan = 1

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.current_c = 0
            while self.grid.get(self.current_r, {}).get(self.current_c) is not None:
                self.current_c += 1
        elif tag in ('td', 'th'):
            self.in_cell = True
            self.cell_content = []
            attr_dict = dict(attrs)
            try:
                self.rowspan = int(attr_dict.get('rowspan', 1))
            except ValueError:
                self.rowspan = 1
            try:
                self.colspan = int(attr_dict.get('colspan', 1))
            except ValueError:
                self.colspan = 1

            while self.grid.get(self.current_r, {}).get(self.current_c) is not None:
                self.current_c += 1

    def handle_endtag(self, tag):
        if tag in ('td', 'th'):
            self.in_cell = False
            text = ''.join(self.cell_content).strip().replace('\n', ' ')

            for r_index in range(self.current_r, self.current_r + self.rowspan):
                if r_index not in self.grid:
                    self.grid[r_index] = {}
                for c_index in range(self.current_c, self.current_c + self.colspan):
                    self.grid[r_index][c_index] = text

            self.current_c += self.colspan
        elif tag == 'tr':
            self.current_r += 1

    def handle_data(self, data):
        data = data.replace('\n', ' ')
        if self.in_cell:
            self.cell_content.append(data)


def html_table_to_md(html_str: str) -> str:
    if not html_str or not isinstance(html_str, str):
        return ''
    if '<tr>' not in html_str.lower():
        return html_str

    parser = TableParser()
    parser.feed(html_str)
    if not parser.grid:
        return html_str

    max_r = max(parser.grid.keys()) if parser.grid else -1
    max_c = max(max(cols.keys()) for cols in parser.grid.values() if cols) if parser.grid else -1
    if max_r < 0 or max_c < 0:
        return html_str

    md_lines = []
    for r_index in range(max_r + 1):
        row = parser.grid.get(r_index, {})
        line = '|'
        for c_index in range(max_c + 1):
            line += f" {row.get(c_index, '')} |"
        md_lines.append(line)

        if r_index == 0:
            sep = '|'
            for _ in range(max_c + 1):
                sep += ' --- |'
            md_lines.append(sep)

    return '\n'.join(md_lines)


def convert_html_tables_in_markdown(markdown_content: str) -> str:
    if not markdown_content or '<table' not in markdown_content.lower():
        return markdown_content

    def replace_table(match: re.Match) -> str:
        table_markdown = html_table_to_md(match.group(0))
        return f'\n\n{table_markdown}\n\n'

    return re.sub(
        r'<table\b[^>]*>.*?</table>',
        replace_table,
        markdown_content,
        flags=re.IGNORECASE | re.DOTALL,
    )


def markdown_table_from_rows(rows: List[List[Any]]) -> str:
    if not rows:
        return ''

    normalized_rows = []
    max_cols = 0
    for row in rows:
        if not isinstance(row, list):
            continue
        normalized_row = [str(cell or '').replace('\n', ' ').strip() for cell in row]
        normalized_rows.append(normalized_row)
        max_cols = max(max_cols, len(normalized_row))

    if not normalized_rows or max_cols <= 0:
        return ''

    md_lines = []
    for row_index, row in enumerate(normalized_rows):
        padded_row = row + [''] * (max_cols - len(row))
        md_lines.append('| ' + ' | '.join(padded_row) + ' |')
        if row_index == 0:
            md_lines.append('| ' + ' | '.join(['---'] * max_cols) + ' |')

    return '\n'.join(md_lines)


class MineruLoader:
    def __init__(
            self,
            file_name: str,
            file_path: str,
            url: str,
            timeout: int = 60,
            headers: Dict = None,
            request_kwargs: Dict = None,
            knowledge_id: int = None,
    ) -> None:
        self.file_name = file_name
        self.file_path = file_path
        self.url = url
        self.timeout = timeout
        self.headers = headers or {}
        self.request_kwargs = request_kwargs or {}
        self.return_format_configured = 'return_format' in self.request_kwargs
        self.return_format = self._normalize_return_format(self.request_kwargs.pop('return_format', 'content_list'))
        self.knowledge_id = knowledge_id
        self.partitions = []
        self.doc_id = ''
        self.local_image_dir = ''
        self.tmp_dir = tempfile.mkdtemp(prefix='bisheng_mineru_')

    @staticmethod
    def _normalize_return_format(return_format: str) -> str:
        if return_format == 'md_content':
            return 'parsed'
        if return_format == 'middle_json':
            return 'middle'
        return return_format

    @staticmethod
    def _dump_json_content(value: Any) -> str:
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False)

    @staticmethod
    def _apply_parse_method_flags(data: Dict[str, Any]) -> None:
        parse_method = data.get('parse_method')
        if parse_method == 'txt':
            data['is_ocr'] = False
        elif parse_method == 'ocr':
            data['is_ocr'] = True

    def _store_images_to_local(self, images_data: Dict[str, Any], doc_id: str) -> Dict[str, str]:
        if not images_data:
            return {}

        image_path_mapping = {}
        self.local_image_dir = os.path.join(self.tmp_dir, doc_id, 'images')
        os.makedirs(self.local_image_dir, exist_ok=True)

        for image_name, image_info in images_data.items():
            try:
                if not isinstance(image_info, str) or not image_info.startswith('data:image/'):
                    continue

                header, base64_data = image_info.split(',', 1)
                format_match = re.search(r'data:image/(\w+)', header)
                image_format = format_match.group(1) if format_match else 'jpg'
                image_file_name = image_name if os.path.splitext(image_name)[1] else f'{image_name}.{image_format}'
                image_path = os.path.join(self.local_image_dir, image_file_name)

                with open(image_path, 'wb') as file:
                    file.write(base64.b64decode(base64_data))

                image_path_mapping[image_name] = f'images/{image_file_name}'
            except Exception as exc:
                logger.warning('mineru_store_image_failed image={} error={}', image_name, exc)

        return image_path_mapping

    @staticmethod
    def _replace_image_links_in_markdown(markdown_content: str, image_path_mapping: Dict[str, str]) -> str:
        if not image_path_mapping:
            return markdown_content

        for image_name, image_url in image_path_mapping.items():
            markdown_content = markdown_content.replace(f'images/{image_name}', image_url)
        return markdown_content

    def load(self) -> List[Document]:
        with open(self.file_path, 'rb') as file:
            data: Dict[str, Any] = {
                'parse_method': 'auto',
                'return_content_list': True,
                'formula_enable': True,
                'table_enable': True,
                'return_images': True,
                **self.request_kwargs,
            }
            if self.return_format == 'parsed':
                data['return_md'] = True
            elif self.return_format == 'middle':
                data['return_middle_json'] = True
            elif self.return_format == 'content_list':
                data['return_content_list'] = True
            self._apply_parse_method_flags(data)
            resp = requests.post(
                self.url,
                files=[('files', file)],
                data=data,
                timeout=self.timeout,
                headers=self.headers,
            )
        resp.raise_for_status()
        result = resp.json()

        results = result.get('results', {})
        if not results:
            raise KnowledgeFileEmptyError()

        first_result = next(iter(results.values()))
        raw_content_list = first_result.get('content_list', '')
        raw_middle_json = first_result.get('middle_json', '')
        content_list = raw_content_list
        middle_json = raw_middle_json
        md_content = first_result.get('md_content', '') or first_result.get('markdown', '')
        images_data = first_result.get('images', {})
        pdf_info = None

        if content_list:
            content_list = json.loads(content_list) if isinstance(content_list, str) else content_list
        if middle_json:
            middle_json = json.loads(middle_json) if isinstance(middle_json, str) else middle_json
            pdf_info = middle_json.get('pdf_info')

        if self.return_format == 'parsed':
            if not md_content:
                raise KnowledgeFileEmptyError()
        elif self.return_format == 'middle':
            if not middle_json:
                raise KnowledgeFileEmptyError()
        elif self.return_format == 'middle_json.pdf_info':
            if not pdf_info:
                raise KnowledgeFileEmptyError()
        elif self.return_format == 'content_list' and self.return_format_configured:
            if not content_list:
                raise KnowledgeFileEmptyError()
        else:
            if not content_list and not pdf_info:
                raise KnowledgeFileEmptyError()

        self.doc_id = str(uuid4())
        image_path_mapping = self._store_images_to_local(images_data, self.doc_id)

        content, metadata = '', {}
        if self.return_format == 'parsed':
            content = convert_html_tables_in_markdown(md_content) if isinstance(md_content, str) else ''
            metadata = {}
        elif self.return_format == 'middle':
            content = self._dump_json_content(raw_middle_json)
            metadata = {}
        elif self.return_format == 'middle_json.pdf_info':
            if pdf_info:
                content, metadata = self.merge_pdf_info(pdf_info)
        elif self.return_format == 'content_list' and self.return_format_configured:
            content = self._dump_json_content(raw_content_list)
            metadata = {}
        else:
            if content_list:
                content, metadata = self.merge_content_list(content_list)
            if not content.strip() and pdf_info:
                logger.warning(
                    'mineru_content_list_empty_fallback_pdf_info file={}',
                    self.file_name,
                )
                content, metadata = self.merge_pdf_info(pdf_info)

        if not content.strip():
            raise KnowledgeFileEmptyError()

        content = self._replace_image_links_in_markdown(content, image_path_mapping)
        logger.info(
            'mineru_load_success file={} has_pdf_info={} content_size={} images={}',
            self.file_name,
            bool(pdf_info),
            len(content),
            len(images_data),
        )
        return [Document(page_content=content, metadata=metadata)]

    async def aload(self) -> List[Document]:
        return await asyncio.to_thread(self.load)

    @staticmethod
    def _has_valid_bbox(bbox: Any) -> bool:
        return isinstance(bbox, list) and len(bbox) >= 4

    def merge_content_list(self, content_list) -> Tuple[str, Dict]:
        content = ''
        bboxes = []
        indexes = []
        pages = []
        types = []

        start_index = 0
        for index, one in enumerate(content_list):
            text_type = one.get('type')
            if text_type == 'image':
                text = f"![image]({one.get('img_path')})\n"
            elif text_type == 'table':
                text = self._table_block_to_text(one)
                if not text:
                    continue
            else:
                text = f"{one.get('text', '')}\n"

            content += text
            bbox = one.get('bbox')
            page_idx = one.get('page_idx', 0)
            if self._has_valid_bbox(bbox):
                pages.append(page_idx)
                bboxes.append(bbox)
                indexes.append([start_index, start_index + len(text)])
                types.append(text_type)
                self.partitions.append({
                    'text': text,
                    'type': text_type,
                    'metadata': {
                        'extra_data': {
                            'bboxes': [bbox],
                            'indexes': [[0, len(text)]],
                            'pages': [page_idx],
                            'types': [text_type],
                        }
                    },
                    'element_id': str(index),
                })
            start_index += len(text)

        return content, {'bboxes': bboxes, 'pages': pages, 'indexes': indexes, 'types': types}

    def merge_pdf_info(self, pdf_info) -> Tuple[str, Dict]:
        content = ''
        bboxes = []
        indexes = []
        pages = []
        types = []

        start_index = 0
        for page_num, page in enumerate(pdf_info):
            page_idx = page.get('page_idx', page_num)
            for block in page.get('preproc_blocks', []):
                text_type = block.get('type', 'text')
                bbox = block.get('bbox', [])
                text = self._block_to_text(text_type, block)
                if not text:
                    continue

                content += text
                if self._has_valid_bbox(bbox):
                    pages.append(page_idx)
                    bboxes.append(bbox)
                    indexes.append([start_index, start_index + len(text)])
                    types.append(text_type)
                    self.partitions.append({
                        'text': text,
                        'type': text_type,
                        'metadata': {
                            'extra_data': {
                                'bboxes': [bbox],
                                'indexes': [[0, len(text)]],
                                'pages': [page_idx],
                                'types': [text_type],
                            }
                        },
                        'element_id': str(len(self.partitions)),
                    })
                start_index += len(text)

        return content, {'bboxes': bboxes, 'pages': pages, 'indexes': indexes, 'types': types}

    @staticmethod
    def _iter_lines(node: Dict) -> Iterable[Dict]:
        for line in node.get('lines', []):
            if isinstance(line, dict):
                yield line
        for child_key in ('blocks', 'para_blocks', 'preproc_blocks'):
            for child in node.get(child_key, []):
                if isinstance(child, dict):
                    yield from MineruLoader._iter_lines(child)

    @staticmethod
    def _span_text(span: Dict) -> str:
        content = span.get('content')
        if content is None:
            content = span.get('text', '')
        if span.get('type') == 'inline_equation':
            content = f'${content}$'
        return str(content)

    @staticmethod
    def _extract_text_from_node(node: Dict) -> str:
        text = ''
        for line in MineruLoader._iter_lines(node):
            line_text = ''
            for span in line.get('spans', []):
                if isinstance(span, dict):
                    line_text += MineruLoader._span_text(span)
            if line_text:
                text += f'{line_text}\n'
        return text

    @staticmethod
    def _normalize_table_content(table_content: Any) -> str:
        if not table_content:
            return ''
        if isinstance(table_content, str):
            return html_table_to_md(table_content) if '<tr>' in table_content.lower() else table_content
        if isinstance(table_content, list):
            return markdown_table_from_rows(table_content)
        return str(table_content)

    @staticmethod
    def _first_table_content_from_node(node: Dict) -> str:
        for key in ('html', 'table_content', 'table_body'):
            table_content = MineruLoader._normalize_table_content(node.get(key))
            if table_content:
                return table_content

        for line in node.get('lines', []):
            if not isinstance(line, dict):
                continue
            for span in line.get('spans', []):
                if not isinstance(span, dict):
                    continue
                if span.get('type') == 'table' or span.get('html') or span.get('table_content') or span.get('table_body'):
                    table_content = MineruLoader._first_table_content_from_node(span)
                    if table_content:
                        return table_content

        for child_key in ('blocks', 'para_blocks', 'preproc_blocks'):
            for child in node.get(child_key, []):
                if isinstance(child, dict):
                    table_content = MineruLoader._first_table_content_from_node(child)
                    if table_content:
                        return table_content

        return ''

    @staticmethod
    def _normalize_text_list(value: Any) -> List[str]:
        if not value:
            return []
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            texts = []
            for item in value:
                if isinstance(item, str):
                    texts.append(item)
                elif isinstance(item, dict):
                    item_text = MineruLoader._extract_text_from_node(item)
                    if item_text:
                        texts.append(item_text.strip())
            return texts
        if isinstance(value, dict):
            text = MineruLoader._extract_text_from_node(value)
            return [text.strip()] if text else []
        return [str(value)]

    @staticmethod
    def _text_list_from_keys(node: Dict, keys: Iterable[str]) -> List[str]:
        texts = []
        seen = set()
        for key in keys:
            for text in MineruLoader._normalize_text_list(node.get(key)):
                if text and text not in seen:
                    texts.append(text)
                    seen.add(text)
        return texts

    @staticmethod
    def _table_block_to_text(block: Dict) -> str:
        table_content = MineruLoader._first_table_content_from_node(block)
        if not table_content:
            return ''

        caption = '\n'.join(MineruLoader._text_list_from_keys(block, TABLE_CAPTION_KEYS))
        note = '\n'.join(MineruLoader._text_list_from_keys(block, TABLE_NOTE_KEYS))

        parts = []
        if caption:
            parts.append(caption)
        parts.append(table_content)
        if note:
            parts.append(note)
        return '\n\n' + '\n'.join(parts) + '\n\n'

    @staticmethod
    def _block_to_text(text_type: str, block: Dict) -> str:
        if text_type in ('text', 'title'):
            return MineruLoader._extract_text_from_node(block)

        if text_type == 'image':
            img_path = block.get('image_path') or block.get('img_path')
            if not img_path:
                for line in block.get('lines', []):
                    for span in line.get('spans', []):
                        if 'image_path' in span:
                            img_path = span['image_path']
                            break
                    if img_path:
                        break
            return f'![image]({img_path})\n' if img_path else ''

        if text_type == 'table':
            return MineruLoader._table_block_to_text(block)

        return ''
