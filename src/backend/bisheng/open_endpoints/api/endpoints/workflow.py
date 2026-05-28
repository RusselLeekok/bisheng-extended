import asyncio
import time
import uuid
from typing import Optional, List
from uuid import UUID

from fastapi import APIRouter, Request, Body, Path, WebSocket, WebSocketException
from fastapi import status as http_status
from fastapi.responses import ORJSONResponse
from loguru import logger
from starlette.responses import StreamingResponse

from bisheng.api.services.workflow import WorkFlowService
from bisheng.api.v1.chat import chat_manager
from bisheng.api.v1.schema.workflow import WorkflowStream, WorkflowEvent, WorkflowEventType
from bisheng.api.v1.schemas import resp_200
from bisheng.chat.types import WorkType
from bisheng.common.constants.enums.telemetry import BaseTelemetryTypeEnum, ApplicationTypeEnum
from bisheng.common.dependencies.user_deps import UserPayload
from bisheng.common.errcode.http_error import NotFoundError, ServerError
from bisheng.common.schemas.telemetry.event_data_schema import ApplicationAliveEventData
from bisheng.common.services import telemetry_service
from bisheng.core.logger import trace_id_var
from bisheng.database.models.api_key import (
    ApiKeyResourceType,
    get_api_key_from_request,
    verify_api_key_resource,
)
from bisheng.database.models.flow import FlowDao, FlowType
from bisheng.open_endpoints.domain.utils import get_default_operator, get_default_operator_async
from bisheng.worker.workflow.redis_callback import RedisCallback
from bisheng.worker.workflow.tasks import (execute_workflow, execute_workflow_local, continue_workflow,
                                           continue_workflow_local, workflow_stateful_worker)
from bisheng.workflow.common.workflow import WorkflowStatus

router = APIRouter(prefix='/workflow', tags=['OpenAPI', 'Workflow'])


def normalize_workflow_code(workflow_code: Optional[str]) -> Optional[str]:
    if workflow_code is None:
        return None
    workflow_code = workflow_code.strip()
    return workflow_code or None


def parse_workflow_uuid(workflow_id: Optional[str]) -> Optional[str]:
    workflow_id = normalize_workflow_code(workflow_id)
    if not workflow_id:
        return None
    try:
        return UUID(workflow_id).hex
    except ValueError:
        return None


async def resolve_workflow_identifier(identifier: Optional[str]):
    identifier = normalize_workflow_code(identifier)
    if not identifier:
        return None

    workflow_uuid = parse_workflow_uuid(identifier)
    if workflow_uuid:
        workflow_info = await FlowDao.aget_flow_by_id(workflow_uuid)
        if workflow_info:
            return workflow_info

    workflow_info = await FlowDao.aget_flow_by_id(identifier)
    if workflow_info:
        return workflow_info

    return await FlowDao.aget_flow_by_workflow_code(identifier)


async def resolve_workflow(workflow_id: Optional[str] = None,
                           workflow_code: Optional[str] = None) -> tuple[str, object]:
    workflow_info = await resolve_workflow_identifier(workflow_code)
    if not workflow_info:
        workflow_info = await resolve_workflow_identifier(workflow_id)

    if not workflow_info:
        if not normalize_workflow_code(workflow_code) and not normalize_workflow_code(workflow_id):
            raise ServerError(msg="workflow_code or workflow_id is required")
        raise NotFoundError.http_exception()

    if not workflow_info or workflow_info.flow_type != FlowType.WORKFLOW.value:
        raise NotFoundError.http_exception()
    return workflow_info.id, workflow_info


def run_workflow_task(task, local_task, args: list, queue: Optional[str]):
    if queue:
        task.apply_async(args, queue=queue)
        return
    logger.warning('workflow worker queue not found, run task in local backend process')
    asyncio.create_task(asyncio.to_thread(local_task, *args))


@router.post('/invoke')
async def invoke_workflow(request: Request,
                          workflow_id: Optional[str] = Body(default=None, description='Workflow UniqueID or workflow code'),
                          workflow_code: Optional[str] = Body(default=None, description='Workflow code or workflow UniqueID'),
                          override: Optional[dict] = Body(default=None, description='override node params'),
                          stream: Optional[bool] = Body(default=True, description='Whether to stream calls'),
                          user_input: Optional[dict] = Body(default=None, description='User input', alias='input'),
                          message_id: Optional[int] = Body(default=None,
                                                           description='MessageID,Once,Unique identifier of user input message'),
                          session_id: Optional[str] = Body(default=None,
                                                           description='会话ID,一次workflow调用的唯一标识')):
    workflow_id, workflow_info = await resolve_workflow(workflow_id, workflow_code)
    api_key_value = get_api_key_from_request(request)
    api_key = verify_api_key_resource(api_key_value, ApiKeyResourceType.WORKFLOW.value, workflow_id)
    login_user = UserPayload.init_login_user_sync(api_key.created_by, '')

    # Resolve Outchat_idAndunique_id
    if not session_id:
        chat_id = uuid.uuid4().hex
        unique_id = f'{chat_id}_async_task_id'
        session_id = unique_id
    else:
        chat_id = session_id.split('_', 1)[0]
        unique_id = session_id
    start_time = time.time()
    logger.debug(f'invoke_workflow: {workflow_id}, {session_id}')
    workflow = RedisCallback(unique_id, workflow_id, chat_id, login_user.user_id,
                             source="api", api_key_id=api_key.id)

    execute_worker = await workflow_stateful_worker.find_task_node(chat_id)
    # Query workflow status
    status_info = workflow.get_workflow_status()
    if not status_info:
        # Initialize workflow
        workflow.set_workflow_data(workflow_info.data, override=override)
        workflow.set_workflow_status(WorkflowStatus.WAITING.value)
        # Start asynchronous task
        run_workflow_task(execute_workflow, execute_workflow_local,
                          [unique_id, workflow_id, chat_id, login_user.user_id, "api", api_key.id],
                          execute_worker)
    elif status_info['status'] == WorkflowStatus.INPUT.value:
        if not user_input:
            raise ServerError(msg="workflow waiting for user input, but user input not provided")
        # Set user input
        if not message_id:
            raise ServerError(msg="message_id is required when providing user input")
        await workflow.async_set_user_input(user_input, message_id, verify_input=True)
        await workflow.async_set_workflow_status(WorkflowStatus.INPUT_OVER.value)
        run_workflow_task(continue_workflow, continue_workflow_local,
                          [unique_id, workflow_id, chat_id, login_user.user_id, "api", api_key.id],
                          execute_worker)

    logger.debug(f'waiting workflow over or input: {workflow_id}, {session_id}')

    async def handle_workflow_event(event_list: List):
        async for event in workflow.get_response_until_break():
            if event.category == WorkflowEventType.NodeRun.value:
                continue
            # Non-streaming requests, filtering out streaming output events generated by nodes
            if not stream and event.category == WorkflowEventType.StreamMsg.value and event.type == 'stream':
                continue
            workflow_stream = WorkflowStream(session_id=session_id,
                                             data=WorkFlowService.convert_chat_response_to_workflow_event(event))
            event_list.append(workflow_stream.data)
            yield f'data: {workflow_stream.model_dump_json()}\n\n'
        tmp_status_info = await workflow.async_get_workflow_status()
        if tmp_status_info['status'] in [WorkflowStatus.SUCCESS.value, WorkflowStatus.FAILED.value]:
            await workflow.async_clear_workflow_status()
        if tmp_status_info['status'] == WorkflowStatus.SUCCESS.value:
            workflow_stream = WorkflowStream(session_id=session_id,
                                             data=WorkflowEvent(event=WorkflowEventType.Close.value))
            event_list.append(workflow_stream.data)
            yield f'data: {workflow_stream.model_dump_json()}\n\n'

    res = []
    # Non-streaming returns a cumulative list of events
    if not stream:
        async for _ in handle_workflow_event(res):
            pass
        end_time = time.time()
        await telemetry_service.log_event(user_id=login_user.user_id,
                                          event_type=BaseTelemetryTypeEnum.APPLICATION_ALIVE,
                                          trace_id=trace_id_var.get(),
                                          event_data=ApplicationAliveEventData(
                                              app_id=workflow_id,
                                              app_name=workflow_info.name,
                                              app_type=ApplicationTypeEnum.WORKFLOW,
                                              chat_id=session_id,
                                              start_time=int(start_time),
                                              end_time=int(end_time)))
        return resp_200(data={
            'session_id': session_id,
            'events': res
        })
    try:
        return StreamingResponse(handle_workflow_event(res), media_type='text/event-stream')
    except Exception as exc:
        logger.exception(f'invoke_workflow error: {str(exc)}')
        return ORJSONResponse(status_code=500, content=str(exc))
    finally:
        end_time = time.time()
        await telemetry_service.log_event(user_id=login_user.user_id,
                                          event_type=BaseTelemetryTypeEnum.APPLICATION_ALIVE,
                                          trace_id=trace_id_var.get(),
                                          event_data=ApplicationAliveEventData(
                                              app_id=workflow_id,
                                              app_name=workflow_info.name,
                                              app_type=ApplicationTypeEnum.WORKFLOW,
                                              chat_id=session_id,
                                              start_time=int(start_time),
                                              end_time=int(end_time)))


@router.post('/stop')
async def stop_workflow(request: Request,
                        workflow_id: Optional[str] = Body(default=None, description='Workflow UniqueID or workflow code'),
                        workflow_code: Optional[str] = Body(default=None, description='Workflow code or workflow UniqueID'),
                        session_id: str = Body(description='SessionsID,Once,workflowUnique identifier of the call')):
    workflow_id, _ = await resolve_workflow(workflow_id, workflow_code)
    api_key_value = get_api_key_from_request(request)
    api_key = verify_api_key_resource(api_key_value, ApiKeyResourceType.WORKFLOW.value, workflow_id)
    login_user = UserPayload.init_login_user_sync(api_key.created_by, '')

    chat_id = session_id.split('_', 1)[0]
    unique_id = session_id
    workflow = RedisCallback(unique_id, workflow_id, chat_id, login_user.user_id,
                             source="api", api_key_id=api_key.id)
    await workflow.async_set_workflow_stop()
    return resp_200()


@router.websocket('/chat/{workflow_id}')
async def workflow_ws(*,
                      workflow_id: str = Path(..., description='Workflow UniqueID or workflow code'),
                      websocket: WebSocket,
                      chat_id: Optional[str] = None):
    """ Use Exempt Login Link """
    try:
        workflow_id, _ = await resolve_workflow(workflow_id)
        # Authorize.jwt_required(auth_from='websocket', websocket=websocket)
        # payload = Authorize.get_jwt_subject()
        login_user = await get_default_operator_async()
        await chat_manager.dispatch_client(websocket, workflow_id, chat_id, login_user, WorkType.WORKFLOW, websocket)
    except WebSocketException as exc:
        logger.error(f'Websocket exception: {str(exc)}')
        await websocket.close(code=http_status.WS_1011_INTERNAL_ERROR, reason=str(exc))
    except Exception as e:
        logger.error(f'Websocket handle error: {str(e)}')
        await websocket.close(code=http_status.WS_1011_INTERNAL_ERROR, reason=str(e))
        


# 工作流测试代码
import json
@router.post('/invoke_test')
async def invoke_workflow_test(request: Request,
                          workflow_id: Optional[str] = Body(default=None, description='Workflow UniqueID or workflow code'),
                          workflow_code: Optional[str] = Body(default=None, description='Workflow code or workflow UniqueID'),
                          override: Optional[dict] = Body(default=None, description='override node params'),
                          stream: Optional[bool] = Body(default=True, description='Whether to stream calls'),
                          user_input: Optional[dict] = Body(default=None, description='User input', alias='input'),
                          message_id: Optional[int] = Body(default=None,
                                                           description='MessageID,Once,Unique identifier of user input message'),
                          session_id: Optional[str] = Body(default=None,
                                                           description='会话ID,一次workflow调用的唯一标识')):
    login_user = await get_default_operator_async()

    workflow_id, workflow_info = await resolve_workflow(workflow_id, workflow_code)

    # Resolve Outchat_idAndunique_id
    if not session_id:
        chat_id = uuid.uuid4().hex
        unique_id = f'{chat_id}_async_task_id'
        session_id = unique_id
    else:
        chat_id = session_id.split('_', 1)[0]
        unique_id = session_id
    start_time = time.time()
    logger.debug(f'invoke_workflow: {workflow_id}, {session_id}')
    workflow = RedisCallback(unique_id, workflow_id, chat_id, login_user.user_id, source="platform")

    execute_worker = await workflow_stateful_worker.find_task_node(chat_id)
    # Query workflow status
    status_info = workflow.get_workflow_status()
    if not status_info:
        # Initialize workflow
        workflow.set_workflow_data(workflow_info.data, override=override)
        workflow.set_workflow_status(WorkflowStatus.WAITING.value)
        # Start asynchronous task
        run_workflow_task(execute_workflow, execute_workflow_local,
                          [unique_id, workflow_id, chat_id, login_user.user_id, "platform"],
                          execute_worker)
    elif status_info['status'] == WorkflowStatus.INPUT.value:
        if not user_input:
            raise ServerError(msg="workflow waiting for user input, but user input not provided")
        # Set user input
        if not message_id:
            raise ServerError(msg="message_id is required when providing user input")
        await workflow.async_set_user_input(user_input, message_id, verify_input=True)
        await workflow.async_set_workflow_status(WorkflowStatus.INPUT_OVER.value)
        run_workflow_task(continue_workflow, continue_workflow_local,
                          [unique_id, workflow_id, chat_id, login_user.user_id, "platform"],
                          execute_worker)

    logger.debug(f'waiting workflow over or input: {workflow_id}, {session_id}')

    async def handle_workflow_event(event_list: List):
        async for event in workflow.get_response_until_break():
            if event.category == WorkflowEventType.NodeRun.value:
                continue
            # Non-streaming requests, filtering out streaming output events generated by nodes
            if not stream and event.category == WorkflowEventType.StreamMsg.value and event.type == 'stream':
                continue
            workflow_stream = WorkflowStream(session_id=session_id,
                                             data=WorkFlowService.convert_chat_response_to_workflow_event(event))
            event_list.append(workflow_stream.data)
            yield f'data: {workflow_stream.model_dump_json()}\n\n'
        tmp_status_info = await workflow.async_get_workflow_status()
        if tmp_status_info['status'] in [WorkflowStatus.SUCCESS.value, WorkflowStatus.FAILED.value]:
            await workflow.async_clear_workflow_status()
        if tmp_status_info['status'] == WorkflowStatus.SUCCESS.value:
            workflow_stream = WorkflowStream(session_id=session_id,
                                             data=WorkflowEvent(event=WorkflowEventType.Close.value))
            event_list.append(workflow_stream.data)
            yield f'data: {workflow_stream.model_dump_json()}\n\n'

    res = []
    # Non-streaming returns a cumulative list of events
    if not stream:
        async for _ in handle_workflow_event(res):
            pass
        end_time = time.time()
        await telemetry_service.log_event(user_id=login_user.user_id,
                                          event_type=BaseTelemetryTypeEnum.APPLICATION_ALIVE,
                                          trace_id=trace_id_var.get(),
                                          event_data=ApplicationAliveEventData(
                                              app_id=workflow_id,
                                              app_name=workflow_info.name,
                                              app_type=ApplicationTypeEnum.WORKFLOW,
                                              chat_id=session_id,
                                              start_time=int(start_time),
                                              end_time=int(end_time)))
        return resp_200(data={
            'session_id': session_id,
            'events': res
        })
    try:
        return StreamingResponse(handle_workflow_event(res), media_type='text/event-stream')
    except Exception as exc:
        logger.exception(f'invoke_workflow error: {str(exc)}')
        return ORJSONResponse(status_code=500, content=str(exc))
    finally:
        end_time = time.time()
        await telemetry_service.log_event(user_id=login_user.user_id,
                                          event_type=BaseTelemetryTypeEnum.APPLICATION_ALIVE,
                                          trace_id=trace_id_var.get(),
                                          event_data=ApplicationAliveEventData(
                                              app_id=workflow_id,
                                              app_name=workflow_info.name,
                                              app_type=ApplicationTypeEnum.WORKFLOW,
                                              chat_id=session_id,
                                              start_time=int(start_time),
                                              end_time=int(end_time)))
        

@router.post('/stop_test')
async def stop_workflow_test(request: Request,
                        workflow_id: Optional[str] = Body(default=None, description='Workflow UniqueID or workflow code'),
                        workflow_code: Optional[str] = Body(default=None, description='Workflow code or workflow UniqueID'),
                        session_id: str = Body(description='SessionsID,Once,workflowUnique identifier of the call')):
    workflow_id, _ = await resolve_workflow(workflow_id, workflow_code)
    login_user = await get_default_operator_async()

    chat_id = session_id.split('_', 1)[0]
    unique_id = session_id
    workflow = RedisCallback(unique_id, workflow_id, chat_id, login_user.user_id, source="api")
    await workflow.async_set_workflow_stop()
    return resp_200()
