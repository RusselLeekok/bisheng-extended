import json
import re
from typing import Optional, Dict, List

import numpy as np
from langchain_core.embeddings import Embeddings
from loguru import logger
from pydantic import Field
from typing_extensions import Self

from bisheng.core.ai import OllamaEmbeddings, OpenAIEmbeddings, AzureOpenAIEmbeddings, DashScopeEmbeddings
from bisheng.llm.domain.const import LLMServerType, LLMModelType
from .base import BishengBase
from ..models import LLMModel, LLMServer
from ..utils import wrapper_bisheng_model_limit_check


def _get_user_kwargs(model_config: dict) -> dict:
    user_kwargs = model_config.get('user_kwargs', {})
    if isinstance(user_kwargs, str) and user_kwargs:
        return json.loads(user_kwargs)
    return user_kwargs if user_kwargs else {}


def _get_ollama_params(params: dict, server_config: dict, model_config: dict) -> dict:
    params['base_url'] = server_config.get('base_url', '').rstrip('/')

    user_kwargs = _get_user_kwargs(model_config)
    user_kwargs.update(params)
    return user_kwargs


def _get_openai_params(params: dict, server_config: dict, model_config: dict) -> dict:
    if server_config:
        params.update({
            'api_key': server_config.get('openai_api_key') or server_config.get('api_key') or 'empty',
            'base_url': server_config.get('openai_api_base', '') or server_config.get('base_url', ''),
        })
        params['base_url'] = params['base_url'].rstrip('/')
    if server_config.get('openai_proxy'):
        params['openai_proxy'] = server_config.get('openai_proxy')
    params["check_embedding_ctx_length"] = False

    user_kwargs = _get_user_kwargs(model_config)
    user_kwargs.update(params)
    return user_kwargs


def _get_azure_openai_params(params: dict, server_config: dict, model_config: dict) -> dict:
    params.update({
        'azure_endpoint': server_config.get('azure_endpoint').rstrip('/'),
        'openai_api_key': server_config.get('openai_api_key'),
        'openai_api_version': server_config.get('openai_api_version'),
        'azure_deployment': params.pop('model'),
    })

    user_kwargs = _get_user_kwargs(model_config)
    user_kwargs.update(params)
    return user_kwargs


def _get_qwen_params(params: dict, server_config: dict, model_config: dict) -> dict:
    params['dashscope_api_key'] = server_config.get('openai_api_key', '')

    user_kwargs = _get_user_kwargs(model_config)
    user_kwargs.update(params)
    return user_kwargs


_node_type: Dict = {
    # Open source inference framework
    LLMServerType.OLLAMA.value: {"client": OllamaEmbeddings, "params_handler": _get_ollama_params},
    LLMServerType.XINFERENCE.value: {"client": OpenAIEmbeddings, "params_handler": _get_openai_params},
    LLMServerType.LLAMACPP.value: {"client": OpenAIEmbeddings, "params_handler": _get_openai_params},
    LLMServerType.VLLM.value: {"client": OpenAIEmbeddings, "params_handler": _get_openai_params},

    # OfficalAPISERVICES
    LLMServerType.OPENAI.value: {"client": OpenAIEmbeddings, "params_handler": _get_openai_params},
    LLMServerType.AZURE_OPENAI.value: {"client": AzureOpenAIEmbeddings, "params_handler": _get_azure_openai_params},
    LLMServerType.QWEN.value: {"client": DashScopeEmbeddings, "params_handler": _get_qwen_params},
    LLMServerType.QIAN_FAN.value: {"client": OpenAIEmbeddings, "params_handler": _get_openai_params},
    LLMServerType.MINIMAX.value: {"client": OpenAIEmbeddings, "params_handler": _get_openai_params},
    LLMServerType.ZHIPU.value: {"client": OpenAIEmbeddings, "params_handler": _get_openai_params},
    LLMServerType.TENCENT.value: {"client": OpenAIEmbeddings, "params_handler": _get_openai_params},
    LLMServerType.VOLCENGINE.value: {"client": OpenAIEmbeddings, "params_handler": _get_openai_params},
    LLMServerType.SILICON.value: {"client": OpenAIEmbeddings, "params_handler": _get_openai_params},
}


class BishengEmbedding(BishengBase, Embeddings):
    """ Use the embedding model that has been launched in model management """

    embedding_ctx_length: int = Field(default=8192, description='embeddingModel Context Length')
    max_retries: int = Field(default=6, description='embeddingNumber of failed model call retries')
    request_timeout: int = Field(default=200, description='embeddingModel Call Timeout')
    model_kwargs: dict = Field(default={}, description='embeddingModel Call Parameters')

    embeddings: Optional[Embeddings] = Field(default=None)

    @classmethod
    async def get_bisheng_embedding(cls, **kwargs) -> Self:
        return await cls.get_class_instance(**kwargs)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.model_id = kwargs.get('model_id')
        if not self.model_id:
            raise Exception('No bulkpost found in Trashembeddingmodel config')
        if "model_info" in kwargs and "server_info" in kwargs:
            self._init_client(model_info=kwargs.pop('model_info'), server_info=kwargs.pop('server_info'), **kwargs)
        else:
            model_info, server_info = self.get_model_server_info_sync(self.model_id)
            self._init_client(model_info=model_info, server_info=server_info, **kwargs)

    def _init_client(self, model_info, server_info, **kwargs):
        ignore_online = kwargs.get('ignore_online', False)
        if not model_info:
            raise Exception('embeddingModel configuration has been deleted, please reconfigure the model')
        if not server_info:
            raise Exception('Service provider configuration has been deleted, please reconfigureembeddingModels')
        if model_info.model_type != LLMModelType.EMBEDDING.value:
            raise Exception(f'Support onlyEmbeddingModel of type, not supported{model_info.model_type}Type of model')
        if not ignore_online and not model_info.online:
            raise Exception(f'{server_info.name}under{model_info.model_name}The model is offline, please contact the administrator to launch the corresponding model')
        logger.debug(
            f'init_bisheng_embedding: server_id: {server_info.id}, model_id: {model_info.id}')
        self.model_info: LLMModel = model_info
        self.server_info: LLMServer = server_info
        self.model_name = model_info.model_name

        class_object = self._get_embedding_class(server_info.type)
        params = self._get_embedding_params(server_info, **kwargs)
        try:
            self.embeddings = class_object(**params)
        except Exception as e:
            logger.exception('init_bisheng_embedding error')
            raise Exception(f'Inisialisasibisheng embeddingComponent failed, please check the configuration or contact the administrator.Error message:{e}')

    @staticmethod
    def _get_embedding_class(server_type: str) -> type[Embeddings]:
        node_type = _node_type.get(server_type)
        if not node_type:
            raise Exception(f'{server_type}Type of service provider is not supportedembedding')
        class_object = node_type.get('client')
        return class_object

    def _get_default_params(self, server_config: dict, model_config: dict, **kwargs) -> dict:
        params = {
            "model": self.model_info.model_name,
        }
        return params

    def _get_embedding_params(self, server_info: LLMServer, **kwargs) -> dict:
        server_config = self.get_server_info_config()
        model_config = self.get_model_info_config()
        default_params = self._get_default_params(server_config, model_config, **kwargs)

        params_handler = _node_type[server_info.type]['params_handler']
        params = params_handler(default_params, server_config, model_config)
        return params

    @wrapper_bisheng_model_limit_check
    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """embedding"""
        ret = self.embeddings.embed_documents(texts)
        return self._normalize_embeddings(ret, texts, retry_invalid=True)

    @wrapper_bisheng_model_limit_check
    def embed_query(self, text: str) -> List[float]:
        """embedding"""
        ret = self.embeddings.embed_query(text)
        normalized = self._normalize_embeddings([ret], [text])
        return normalized[0] if normalized else []

    def _normalize_embeddings(
        self,
        embeddings: List[List[float]],
        texts: Optional[List[str]] = None,
        retry_invalid: bool = False,
    ) -> List[List[float]]:
        if not embeddings:
            return embeddings
        if texts and len(embeddings) != len(texts):
            raise ValueError(f"embedding result size mismatch: vectors={len(embeddings)}, texts={len(texts)}")

        normalized = []
        for index, embedding in enumerate(embeddings):
            vector = np.array(embedding, dtype=float)
            text_preview = self._get_text_preview(texts, index)
            if not np.all(np.isfinite(vector)):
                if retry_invalid and texts and index < len(texts):
                    vector = self._retry_embed_text(texts[index], index)
                else:
                    raise ValueError(
                        f"embedding vector contains NaN or infinity at index {index}, text_preview={text_preview}"
                    )

            norm = np.linalg.norm(vector)
            if not np.isfinite(norm) or norm == 0:
                if retry_invalid and texts and index < len(texts):
                    vector = self._retry_embed_text(texts[index], index)
                    norm = np.linalg.norm(vector)
                else:
                    raise ValueError(
                        f"embedding vector norm is invalid at index {index}: {norm}, text_preview={text_preview}"
                    )

            if norm != 1:
                vector = vector / norm
            normalized.append(vector.tolist())
        return normalized

    @staticmethod
    def _get_text_preview(texts: Optional[List[str]], index: int) -> str:
        if not texts or index >= len(texts):
            return ""
        return texts[index][:200].replace("\n", "\\n")

    def _retry_embed_text(self, text: str, index: int) -> np.ndarray:
        candidates = [
            text,
            self._clean_embedding_text(text),
            self._clean_embedding_text(text)[:2000],
            self._clean_embedding_text(text)[:1000],
        ]
        last_error = ""
        for candidate_index, candidate in enumerate(candidates):
            if not candidate.strip():
                continue
            try:
                retry_ret = self.embeddings.embed_documents([candidate])
                if not retry_ret:
                    last_error = "empty embedding result"
                    continue
                vector = np.array(retry_ret[0], dtype=float)
                norm = np.linalg.norm(vector)
                if np.all(np.isfinite(vector)) and np.isfinite(norm) and norm != 0:
                    if candidate_index > 0:
                        logger.warning(
                            f"embedding_invalid_retry_success index={index} candidate={candidate_index}"
                        )
                    return vector
                last_error = f"invalid vector norm={norm}"
            except Exception as exc:
                last_error = str(exc)

        text_preview = text[:200].replace("\n", "\\n")
        raise ValueError(
            f"embedding vector remains invalid after retry at index {index}, "
            f"last_error={last_error}, text_preview={text_preview}"
        )

    @staticmethod
    def _clean_embedding_text(text: str) -> str:
        text = re.sub(r"</?[^>]+>", " ", text)
        text = text.replace("\x00", " ")
        return re.sub(r"\s+", " ", text).strip()
