import copy
import json
import re
import time
from enum import Enum
from typing import Any, List, Dict
from urllib.parse import urlparse, unquote

from json_repair import json_repair
from langchain_core.messages import SystemMessage, HumanMessage
from loguru import logger

from bisheng.api.services.knowledge import KnowledgeService
from bisheng.api.services.knowledge_imp import read_chunk_text
from bisheng.api.v1.schemas import FileProcessBase
from bisheng.chat.types import IgnoreException
from bisheng.common.constants.enums.telemetry import ApplicationTypeEnum
from bisheng.common.errcode.knowledge import KnowledgeFileNotSupportedError
from bisheng.core.cache.utils import file_download
from bisheng.knowledge.domain.knowledge_rag import KnowledgeRag
from bisheng.llm.domain.services import LLMService
from bisheng.utils import generate_uuid
from bisheng.workflow.callback.event import GuideQuestionData
from bisheng.workflow.nodes.base import BaseNode
from bisheng.workflow.nodes.input.const import InputFileMetadata


class ParseModeEnum(str, Enum):
    KEEP_RAW = 'keep_raw'
    EXTRACT_TEXT = 'extract_text'
    INGEST_TO_KNOWLEDGE_BASE = 'ingest_to_temp_kb'


class InputNode(BaseNode):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Node Current Version
        self._current_v = 2
        # Whether the record is a conversation or a form
        self._tab = self.node_data.tab['value']

        # Record what type of variable this is
        self._node_params_map = {}
        new_node_params = {}
        # The maximum length of the input file in the dialog box, more than this length will be truncated

        if self.node_data.v < self._current_v:
            raise IgnoreException(f'{self.name} -- workflow node is update')

        self._original_node_params = copy.deepcopy(self.node_params)

        # save user set file key -> file key info
        self._file_key_map = {}

        if self.is_dialog_input():
            new_node_params['user_input'] = self.node_params['user_input']
            new_node_params['dialog_files_content'] = self.node_params.get('dialog_files_content', [])
        else:
            for value_info in self.node_params['form_input']:
                value_key = value_info['key']
                # The file key needs to be re-generated to avoid parse type not ingest to knowledge base
                if value_info["type"] == "file":
                    value_key = f"file_{generate_uuid()[:8]}"
                    self._file_key_map[value_info['key']] = value_info
                new_node_params[value_key] = value_info.get(
                    'default_value', '') if value_info.get('type') == 'text' else value_info['value']
                self._node_params_map[value_key] = value_info
                if value_info.get('type') == 'text':
                    self.graph_state.set_variable_type_by_str(
                        f'{self.id}.{value_key}', value_info.get('data_type') or 'string')

        self.node_params = new_node_params
        self._image_ext = ['png', 'jpg', 'jpeg', 'bmp']

        self._vector_client = None
        self._es_client = None

    def is_dialog_input(self):
        """ Whether the input is in the form of a conversation """
        if self._tab == 'dialog_input':
            return True
        elif self._tab == 'form_input':
            return False
        raise IgnoreException(f'{self.name} -- workflow node is update')

    def dump_snapshot(self) -> Dict[str, Any]:
        snapshot = super().dump_snapshot()
        snapshot.update({
            'node_params_map': copy.deepcopy(self._node_params_map),
            'file_key_map': copy.deepcopy(self._file_key_map),
        })
        return snapshot

    def load_snapshot(self, snapshot: Dict[str, Any] | None):
        super().load_snapshot(snapshot)
        if not snapshot:
            return
        if 'node_params_map' in snapshot:
            self._node_params_map = copy.deepcopy(snapshot['node_params_map'])
        if 'file_key_map' in snapshot:
            self._file_key_map = copy.deepcopy(snapshot['file_key_map'])

    def get_input_schema(self) -> Any:
        if self.is_dialog_input():
            try:
                self.handle_recommended_questions()
            except Exception as e:
                logger.exception("handle recommended questions error")
            user_input_info = self.node_data.get_variable_info('user_input')
            user_input_info.value = [
                self.node_data.get_variable_info('dialog_files_content'),
                self.node_data.get_variable_info('dialog_file_accept'),
                self.node_data.get_variable_info('user_input_file'),
            ]
            return user_input_info
        form_input_info = self.node_data.get_variable_info('form_input')
        form_variables = copy.deepcopy(self._node_params_map)
        res = []
        for one_key, one in form_variables.items():
            one['key'] = one_key
            if isinstance(one.get('value'), str):
                one['value'], _ = self.parse_msg_with_variables(one['value'])
            if one.get('type') == 'text':
                one['data_type'] = one.get('data_type') or 'string'
                default_value = one.get('default_value') if one.get('default_value') is not None else ''
                if isinstance(default_value, str):
                    one['default_value'], _ = self.parse_msg_with_variables(default_value)
                else:
                    one['default_value'] = default_value
            res.append(one)
        form_input_info.value = res
        return form_input_info

    def handle_recommended_questions(self):
        recommended_questions_flag = self._original_node_params.get('recommended_questions_flag', False)
        if not recommended_questions_flag:
            return
        recommended_llm = self._original_node_params.get('recommended_llm', 0)
        recommended_system_prompt = self._original_node_params.get('recommended_system_prompt', '')
        recommended_history_num = self._original_node_params.get('recommended_history_num', 3)
        if not recommended_llm or not recommended_system_prompt or not recommended_history_num:
            logger.debug(f"{self.name} recommended questions config incomplete")
            return
        chat_history = self.graph_state.get_history_memory(recommended_history_num)
        if not chat_history:
            logger.debug(f"{self.name} recommended questions chat history is empty")
            return
        recommended_system_prompt, _ = self.parse_msg_with_variables(recommended_system_prompt)
        llm_obj = LLMService.get_bisheng_llm_sync(model_id=recommended_llm,
                                                  app_id=self.workflow_id,
                                                  app_name=self.workflow_name,
                                                  app_type=ApplicationTypeEnum.WORKFLOW,
                                                  user_id=self.user_id)
        user_prompt = f"# Current Conversation Context\n{chat_history}"
        result = llm_obj.invoke([SystemMessage(content=recommended_system_prompt), HumanMessage(content=user_prompt)])
        result = result.content
        try:
            result = json.loads(result)
        except json.decoder.JSONDecodeError:
            logger.debug("received non-json response from LLM, try json repair")
            try:
                result = json_repair.loads(result, skip_json_loads=True)
            except Exception as e:
                logger.error(f"json repair failed: {e}")
                return
        logger.debug(f"received response from LLM, result is {result}")
        if not isinstance(result, dict):
            return
        questions = []
        for key, value in result.items():
            if isinstance(value, list):
                questions = value
                break
        if not questions:
            return
        self.callback_manager.on_guide_question(data=GuideQuestionData(node_id=self.id, name=self.name,
                                                                       unique_id=generate_uuid(),
                                                                       guide_question=questions[:3]))

    def _parse_upload_file_variables(self, key_info: Dict, key_value: Dict) -> Dict:
        """
         parse upload_file variables
         Documented metadataData, full-text files, minio file paths, image files path
        """
        # Compatible processing of historical versions of nodes
        if self.node_data.v <= self._current_v:
            if self.is_dialog_input():
                key_value.pop("dialog_file_paths", None)
            return key_value

        file_parse_mode = key_info.get('file_parse_mode', ParseModeEnum.INGEST_TO_KNOWLEDGE_BASE)
        ret = {}
        if file_parse_mode == ParseModeEnum.KEEP_RAW:
            if key_info.get("file_type") in ["image", "all"]:
                ret[key_info['image_file']] = key_value.get(key_info['image_file'], [])
            ret[key_info['file_path']] = key_value.get(key_info['file_path'], [])
        elif file_parse_mode == ParseModeEnum.EXTRACT_TEXT:
            ret[key_info['file_content']] = key_value.get(key_info['file_content'], "")
        else:
            ret[key_info['key']] = key_value.get(key_info['key'], [])
        return ret

    def _run(self, unique_id: str):
        if self.is_dialog_input():
            key_info = {
                "key": "dialog_files",
                "file_content": "dialog_files_content",
                "file_path": "dialog_file_paths",
                "image_file": "dialog_image_files",
                "file_type": self._original_node_params.get("dialog_file_accept"),
                "file_parse_mode": self._original_node_params.get("file_parse_mode", ParseModeEnum.EXTRACT_TEXT),
                "file_content_size": self._original_node_params.get("dialog_files_content_size", 15000)
            }
            # Input in the form of a dialog
            result = self.parse_upload_file("dialog_files", key_info, self.node_params.get('dialog_files_content', []))
            res = {
                'user_input': self.node_params['user_input'],
            }
            result.pop("dialog_files", None)
            res.update(self._parse_upload_file_variables(key_info, result))

            self.graph_state.save_context(content=f'{res.get("dialog_files_content", "")}\n{res["user_input"]}',
                                          msg_sender='human')
            return res

        ret = {}
        human_input = ""
        # The corresponding file upload needs to be processed in the form
        for key, value in self.node_params.items():
            key_info = self._node_params_map[key]
            if isinstance(key_info.get('value'), str) and key_info.get('value'):
                label, _ = self.parse_msg_with_variables(key_info.get('value'))
            else:
                label = key_info.get('key') or key
            if key_info['type'] == 'file':
                new_params = self.parse_upload_file(key, key_info, value)
                ret.update(self._parse_upload_file_variables(key_info, new_params))

                if new_params[key_info['key']]:
                    content = ""
                    for one in new_params[key_info['key']]:
                        content += f"{one.get('document_name', '')},"
                    human_input += f"{label}: {content.rstrip(',')}\n"
            else:
                if key_info.get('type') == 'text' and isinstance(value, str):
                    value, _ = self.parse_msg_with_variables(value)
                if key_info.get('type') == 'text':
                    value = self.graph_state.coerce_variable_value(f'{self.id}.{key}', value)
                ret[key] = value
                human_input += f"{label}: {value}\n"
        self.graph_state.save_context(content=f'{human_input}', msg_sender='human')
        return ret

    def parse_log(self, unique_id: str, result: dict) -> Any:
        ret = []
        for k, v in result.items():
            if (self._node_params_map.get(k) and self._node_params_map[k]['type'] == 'file') or (
                    self._file_key_map.get(k) and self._file_key_map[k]['type'] == 'file'):
                continue
            ret.append({"key": f'{self.id}.{k}', "value": v, "type": "variable"})
        return [ret]

    def get_upload_file_path_content(
            self,
            file_url: str,
            parse_only: bool = False,
            mineru_request_kwargs: dict | None = None,
    ) -> (list, list):
        """
        params:
            file_url: upload to minio share url
        return:
            0: chunks list
            1: metadata list
        """
        filepath, file_name = file_download(file_url)

        texts = []
        metadatas = []
        try:
            file_rule = FileProcessBase(knowledge_id=0)
            from bisheng.knowledge.rag.file_parse_pipeline import FileParseRequest, TempFilePipeline

            pipeline_result = TempFilePipeline(FileParseRequest(
                invoke_user_id=self.user_id,
                input_file=filepath,
                file_name=file_name,
                separator=file_rule.separator,
                separator_rule=file_rule.separator_rule,
                chunk_size=file_rule.chunk_size,
                chunk_overlap=0,
                knowledge_id=None,
                retain_images=file_rule.retain_images,
                enable_formula=file_rule.enable_formula,
                force_ocr=file_rule.force_ocr,
                filter_page_header_footer=file_rule.filter_page_header_footer,
                excel_rule=file_rule.excel_rule,
                no_summary=True,
                parse_only=parse_only,
                mineru_request_kwargs=mineru_request_kwargs,
            )).run()
            texts = pipeline_result.texts
            metadatas = pipeline_result.metadatas
        except KnowledgeFileNotSupportedError as e:
            logger.warning('input node file type is not support')
            pass

        return texts, metadatas

    def init_vector_clients(self):
        if self._vector_client is None:
            embedding = LLMService.get_knowledge_default_embedding(self.user_id)
            if not embedding:
                raise Exception('No default configured embedding Models')
            milvus_collection_name = self.get_milvus_collection_name(getattr(embedding, 'model_id'))
            self._vector_client = KnowledgeRag.init_milvus_vectorstore(milvus_collection_name, embedding,
                                                                       metadata_schemas=InputFileMetadata)
            self._es_client = KnowledgeRag.init_es_vectorstore_sync(self.tmp_collection_name,
                                                                    metadata_schemas=InputFileMetadata)

    @staticmethod
    def _append_unique_image_path(image_files_path: List[str], image_path: Any):
        if isinstance(image_path, str) and image_path and image_path not in image_files_path:
            image_files_path.append(image_path)

    @classmethod
    def _collect_image_paths_from_json(cls, value: Any, image_files_path: List[str]):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {'img_path', 'image_path'}:
                    cls._append_unique_image_path(image_files_path, item)
                else:
                    cls._collect_image_paths_from_json(item, image_files_path)
        elif isinstance(value, list):
            for item in value:
                cls._collect_image_paths_from_json(item, image_files_path)

    @classmethod
    def _collect_image_paths_from_texts(cls, texts: List[str], image_files_path: List[str]):
        for text in texts:
            if not isinstance(text, str) or not text:
                continue

            for image_path in re.findall(r'!\[[^\]]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)', text):
                cls._append_unique_image_path(image_files_path, image_path)

            try:
                parsed_text = json.loads(text)
            except json.JSONDecodeError:
                continue
            cls._collect_image_paths_from_json(parsed_text, image_files_path)

    def parse_upload_file(self, key: str, key_info: dict, value: List[str]) -> dict | None:
        """
         parse upload_file
         Documented metadataData, full-text files, minio file paths, image files path
        """
        # Parsing the file. need return values
        all_metadata = []
        all_file_content = ''
        original_file_path = []
        image_files_path = []
        if not value:
            logger.warning(f"{self.id}.{key} value is None")
            return {
                key_info['key']: all_metadata,
                key_info['file_content']: all_file_content,
                key_info['file_path']: original_file_path,
                key_info['image_file']: image_files_path
            }

        file_parse_mode = key_info.get('file_parse_mode', ParseModeEnum.INGEST_TO_KNOWLEDGE_BASE)
        file_content_max_size = int(key_info.get('file_content_size', 15000))
        raw_json_file_content = bool(key_info.get('raw_json_file_content'))
        raw_json_file_items = []

        file_id = generate_uuid()

        file_content_length = 0
        for one_file_url in value:
            url_obj = urlparse(one_file_url)
            file_name = unquote(url_obj.path.split('/')[-1])
            # get file original name
            file_name = KnowledgeService.get_upload_file_original_name(file_name)
            all_metadata.append({
                "document_id": file_id,
                "document_name": file_name,
                "knowledge_id": self.workflow_id,
                "upload_time": int(time.time()),
                "bbox": '',  # Temporary files cannot be traced because the source files are not persisted
            })

            file_ext = file_name.split('.')[-1].lower()
            logger.debug(f"{self.id}.{key} file_parse_mode is keep_raw")
            original_file_path.append(one_file_url)
            if file_ext in self._image_ext:
                image_files_path.append(one_file_url)

            if file_parse_mode == ParseModeEnum.KEEP_RAW:
                continue

            texts, metadatas = self.get_upload_file_path_content(
                one_file_url,
                parse_only=file_parse_mode == ParseModeEnum.EXTRACT_TEXT,
                mineru_request_kwargs=key_info.get('mineru_request_kwargs'),
            )
            self._collect_image_paths_from_texts(texts, image_files_path)
            if file_content_length < file_content_max_size:
                file_content = "\n".join(texts)
                if raw_json_file_content:
                    try:
                        parsed_content = json.loads(file_content)
                    except json.JSONDecodeError:
                        parsed_content = file_content
                    raw_json_file_items.append({
                        'file_name': file_name,
                        'content': parsed_content,
                    })
                    file_content_length += len(file_content)
                else:
                    file_content = file_content[:file_content_max_size - file_content_length]
                    file_content_length += len(file_content)
                    all_file_content += f"[file name]: {file_name}\n[file content begin]\n{file_content}\n[file content end]\n"
            if not texts:
                logger.debug(f"{self.id}.{key} extract file text is empty")
                continue
            if file_parse_mode == ParseModeEnum.EXTRACT_TEXT:
                continue

            self.init_vector_clients()
            new_metadata = []
            # A file corresponding to the same variable, placed in a file_id mile
            for one in metadatas:
                metadata = one.model_dump()
                metadata.update(all_metadata[-1])
                new_metadata.append(metadata)

            # Uploaded to milvus And es
            logger.debug(f'workflow_add_vectordb file={key} file_name={file_name} file_id={file_id}')
            self._vector_client.add_texts(texts=texts, metadatas=new_metadata)

            logger.debug(f'workflow_add_es file={key} file_name={file_name} file_id={file_id}')
            self._es_client.add_texts(texts=texts, metadatas=new_metadata)

            logger.debug(f'workflow_record_file_metadata file={key} file_name={file_name}')
            all_metadata[-1] = new_metadata[0]
        if raw_json_file_content and raw_json_file_items:
            raw_json_content = (
                raw_json_file_items[0]['content']
                if len(raw_json_file_items) == 1 else raw_json_file_items
            )
            all_file_content = json.dumps(raw_json_content, ensure_ascii=False)
        # Documentation metadata, other nodes according to metadataData to retrieve corresponding files
        return {
            key_info['key']: all_metadata,
            key_info['file_content']: all_file_content,
            key_info['file_path']: original_file_path,
            key_info['image_file']: image_files_path
        }
