import json
from typing import Tuple, Union

from langchain_core.runnables import RunnableConfig
from loguru import logger
from sqlmodel import select

from bisheng.api.v1.callback import AsyncStreamingLLMCallbackHandler
from bisheng.chat.stop import GenerationStopped
from bisheng.core.database import get_sync_db_session
from bisheng.database.models.message import ChatMessage
from bisheng.processing.process import fix_memory_inputs, format_actions


async def get_result_and_steps(langchain_object, inputs: Union[dict, str], **kwargs):
    """Get result and thought from extracted json"""

    try:
        if hasattr(langchain_object, 'verbose'):
            langchain_object.verbose = True

        if hasattr(langchain_object, 'return_intermediate_steps'):
            # https://github.com/hwchase17/langchain/issues/2068
            # Deactivating until we have a frontend solution
            # to display intermediate steps
            langchain_object.return_intermediate_steps = True
        try:
            fix_memory_inputs(langchain_object)
        except Exception as exc:
            logger.error(exc)

        # Load history from database into memory (consistent with process_graph_cached)
        # Only load when memory is empty (first call); subsequent calls rely on
        # ainvoke() internal save_context() to accumulate history naturally.
        session_id = kwargs.get('session_id') or kwargs.get('chat_id')
        history_count = kwargs.get('history_count', 30)
        if (session_id
                and hasattr(langchain_object, 'memory')
                and langchain_object.memory is not None):
            memory = langchain_object.memory
            chat_messages = getattr(getattr(memory, 'chat_memory', None), 'messages', [])
            if not chat_messages:
                try:
                    with get_sync_db_session() as db_session:
                        history = db_session.exec(
                            select(ChatMessage).where(
                                ChatMessage.chat_id == session_id,
                                ChatMessage.category.in_(['question', 'answer']),
                            ).order_by(ChatMessage.id.desc()).limit(history_count)
                        ).all()
                    history = list(reversed(history))
                    next_loop = -1
                    for index, chat_message in enumerate(history):
                        if index + 1 >= len(history):
                            continue
                        if index <= next_loop:
                            continue
                        if not chat_message.is_bot and history[index + 1].is_bot:
                            next_loop = index + 1
                            if not chat_message.message or not chat_message.message.startswith('{'):
                                continue
                            inputs_history = json.loads(chat_message.message)
                            outputs_history = {langchain_object.output_keys[0]: history[next_loop].message}
                            langchain_object.memory.save_context(inputs_history, outputs_history)
                except Exception as exc:
                    logger.warning('load_history_failed error={}', exc)

        async_callbacks = [AsyncStreamingLLMCallbackHandler(**kwargs)]
        output = await langchain_object.ainvoke(inputs, config=RunnableConfig(callbacks=async_callbacks))

        intermediate_steps = (output.get('intermediate_steps', [])
                              if isinstance(output, dict) else [])
        source_document = (output.get('source_documents', '') if isinstance(output, dict) else '')
        # Default copywriting for cases where the return is empty
        if isinstance(output, dict):
            result = output.get(langchain_object.output_keys[0])
        else:
            result = output

        try:
            if intermediate_steps and isinstance(intermediate_steps[0], Tuple):
                thought = format_actions(intermediate_steps)
            else:
                thought = intermediate_steps
        except Exception as exc:
            logger.exception(exc)
            thought = ''
    except GenerationStopped:
        raise
    except Exception as exc:
        logger.exception(exc)
        raise ValueError(f'Error: {str(exc)}') from exc
    return result, thought, source_document
