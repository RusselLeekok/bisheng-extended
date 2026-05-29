import asyncio
import base64
import json
import os
import re
import tempfile
from html.parser import HTMLParser
from typing import Any, Dict, List, Tuple
from uuid import uuid4

import requests
from langchain_community.docstore.document import Document
from loguru import logger

from bisheng.common.errcode.knowledge import KnowledgeFileEmptyError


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
        self.knowledge_id = knowledge_id
        self.partitions = []
        self.doc_id = ''
        self.local_image_dir = ''
        self.tmp_dir = tempfile.mkdtemp(prefix='bisheng_mineru_')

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
                image_file_name = f'{image_name}.{image_format}'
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
                'return_md': False,
                'return_content_list': True,
                'return_middle_json': True,
                'formula_enable': True,
                'table_enable': True,
                'return_images': True,
                **self.request_kwargs,
            }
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
        content_list = first_result.get('content_list', '')
        middle_json = first_result.get('middle_json', '')
        images_data = first_result.get('images', {})
        pdf_info = None

        if content_list:
            content_list = json.loads(content_list) if isinstance(content_list, str) else content_list
        if middle_json:
            middle_json = json.loads(middle_json) if isinstance(middle_json, str) else middle_json
            pdf_info = middle_json.get('pdf_info')
        if not content_list and not pdf_info:
            raise KnowledgeFileEmptyError()

        self.doc_id = str(uuid4())
        image_path_mapping = self._store_images_to_local(images_data, self.doc_id)

        if pdf_info:
            content, metadata = self.merge_pdf_info(pdf_info)
        else:
            content, metadata = self.merge_content_list(content_list)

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
                table_content = one.get('table_content')
                if not table_content:
                    continue
                if '<tr>' in table_content.lower():
                    table_content = html_table_to_md(table_content)
                table_footnote = '\n'.join(one.get('table_footnote', []))
                text = f'\n\n{table_content}\n{table_footnote}\n\n'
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
    def _block_to_text(text_type: str, block: Dict) -> str:
        if text_type in ('text', 'title'):
            text = ''
            for line in block.get('lines', []):
                for span in line.get('spans', []):
                    content = span.get('content', '')
                    if span.get('type') == 'inline_equation':
                        content = f'${content}$'
                    text += content
                text += '\n'
            return text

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
            html_str = ''
            for line in block.get('lines', []):
                for span in line.get('spans', []):
                    if span.get('type') == 'table' and span.get('html'):
                        html_str = span.get('html')
                        break
                if html_str:
                    break
            if not html_str:
                for sub_block in block.get('blocks', []):
                    for line in sub_block.get('lines', []):
                        for span in line.get('spans', []):
                            if span.get('type') == 'table' and span.get('html'):
                                html_str = span.get('html')
                                break
                        if html_str:
                            break
                    if html_str:
                        break

            return f'\n\n{html_table_to_md(html_str)}\n\n' if html_str else ''

        return ''
