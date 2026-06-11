from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger
from sqlmodel import func, select

from bisheng.api.v1.schemas import resp_200
from bisheng.common.dependencies.user_deps import UserPayload
from bisheng.core.database import get_async_db_session
from bisheng.database.models.api_key import (
    ApiKey,
    ApiKeyCreate,
    ApiKeyDao,
    ApiKeyRead,
    ApiKeyResourceDao,
    ApiKeyResourceItem,
    ApiKeyResourceType,
    ApiKeyStatus,
    ApiKeyUpdate,
    generate_api_key,
)
from bisheng.database.models.flow import FlowDao, FlowStatus, FlowType
from bisheng.database.models.message import ChatMessageDao
from bisheng.database.models.role_access import WebMenuResource
from bisheng.database.models.session import MessageSession, MessageSessionDao
from bisheng.user.domain.models.user import UserDao

router = APIRouter(prefix='/api_key', tags=['ApiKey'])


async def get_api_key_manager(
        login_user: UserPayload = Depends(UserPayload.get_login_user),
) -> UserPayload:
    if login_user.is_admin():
        return login_user

    db_user = await UserDao.aget_user(login_user.user_id)
    if not db_user:
        raise HTTPException(status_code=403, detail='No API Key management permission')

    _, web_menu = await login_user.get_roles_web_menu(db_user)
    if WebMenuResource.API_KEY.value not in set(web_menu):
        logger.warning(
            'api_key_manager_denied user_id={} roles={} web_menu={}',
            login_user.user_id,
            login_user.user_role,
            web_menu,
        )
        raise HTTPException(status_code=403, detail='No API Key management permission')

    return login_user


def _resource_name_map(resources) -> dict[tuple[str, str], str]:
    assistant_ids = [
        one.resource_id for one in resources
        if one.resource_type == ApiKeyResourceType.ASSISTANT.value
    ]
    workflow_ids = [
        one.resource_id for one in resources
        if one.resource_type == ApiKeyResourceType.WORKFLOW.value
    ]

    name_map = {}
    if assistant_ids:
        assistants, _ = FlowDao.get_all_apps(
            id_list=assistant_ids,
            flow_type=FlowType.ASSISTANT.value,
            page=0,
            limit=0,
        )
        name_map.update({
            (ApiKeyResourceType.ASSISTANT.value, one['id']): one['name']
            for one in assistants
        })

    if workflow_ids:
        workflows, _ = FlowDao.get_all_apps(
            id_list=workflow_ids,
            flow_type=FlowType.WORKFLOW.value,
            page=0,
            limit=0,
        )
        name_map.update({
            (ApiKeyResourceType.WORKFLOW.value, one['id']): one['name']
            for one in workflows
        })

    return name_map


def build_api_key_read(api_key: ApiKey) -> ApiKeyRead:
    resources = ApiKeyResourceDao.get_by_api_key_id(api_key.id)
    name_map = _resource_name_map(resources)

    return ApiKeyRead(
        **api_key.model_dump(),
        resources=[
            ApiKeyResourceItem(
                resource_type=one.resource_type,
                resource_id=one.resource_id,
                resource_name=name_map.get((one.resource_type, one.resource_id)),
            )
            for one in resources
        ],
    )


def validate_api_key_resources(resources: list[ApiKeyResourceItem] | None):
    if not resources:
        return

    valid_resource_types = {one.value for one in ApiKeyResourceType}
    invalid_types = {one.resource_type for one in resources if one.resource_type not in valid_resource_types}
    if invalid_types:
        raise HTTPException(status_code=400, detail=f'Unsupported resource type: {list(invalid_types)}')

    assistant_ids = [
        one.resource_id for one in resources
        if one.resource_type == ApiKeyResourceType.ASSISTANT.value
    ]
    workflow_ids = [
        one.resource_id for one in resources
        if one.resource_type == ApiKeyResourceType.WORKFLOW.value
    ]

    if assistant_ids:
        assistants, _ = FlowDao.get_all_apps(
            status=FlowStatus.ONLINE.value,
            id_list=assistant_ids,
            flow_type=FlowType.ASSISTANT.value,
            page=0,
            limit=0,
        )
        online_assistant_ids = {one['id'] for one in assistants}
        invalid_assistant_ids = set(assistant_ids) - online_assistant_ids
        if invalid_assistant_ids:
            raise HTTPException(
                status_code=400,
                detail=f'Only online assistants can be authorized: {list(invalid_assistant_ids)}',
            )

    if workflow_ids:
        workflows, _ = FlowDao.get_all_apps(
            status=FlowStatus.ONLINE.value,
            id_list=workflow_ids,
            flow_type=FlowType.WORKFLOW.value,
            page=0,
            limit=0,
        )
        online_workflow_ids = {one['id'] for one in workflows}
        invalid_workflow_ids = set(workflow_ids) - online_workflow_ids
        if invalid_workflow_ids:
            raise HTTPException(
                status_code=400,
                detail=f'Only online workflows can be authorized: {list(invalid_workflow_ids)}',
            )


def _build_resource_options(items: list[dict], resource_type: str) -> list[dict]:
    user_ids = list({one.get('user_id') for one in items if one.get('user_id')})
    users = UserDao.get_user_by_ids(user_ids) if user_ids else []
    user_name_map = {one.user_id: one.user_name for one in users}

    return [
        {
            'id': one['id'],
            'name': one['name'],
            'user_id': one.get('user_id'),
            'user_name': user_name_map.get(one.get('user_id')),
            'resource_type': resource_type,
            'status': one.get('status'),
        }
        for one in items
    ]


@router.get('/resources')
def list_api_key_resources(
        login_user: UserPayload = Depends(get_api_key_manager),
):
    assistants, _ = FlowDao.get_all_apps(
        status=FlowStatus.ONLINE.value,
        flow_type=FlowType.ASSISTANT.value,
        page=0,
        limit=0,
    )
    workflows, _ = FlowDao.get_all_apps(
        status=FlowStatus.ONLINE.value,
        flow_type=FlowType.WORKFLOW.value,
        page=0,
        limit=0,
    )

    data = [
        *_build_resource_options(assistants, ApiKeyResourceType.ASSISTANT.value),
        *_build_resource_options(workflows, ApiKeyResourceType.WORKFLOW.value),
    ]
    return resp_200({
        'data': data,
        'total': len(data),
    })


@router.get('/list')
def list_api_keys(
        name: str = Query(default=None),
        page_size: int = Query(default=20),
        page_num: int = Query(default=1),
        login_user: UserPayload = Depends(get_api_key_manager),
):
    data, total = ApiKeyDao.list(keyword=name, page=page_num, limit=page_size)
    return resp_200({
        'data': [build_api_key_read(one) for one in data],
        'total': total,
    })


@router.get('/invoke/list')
async def list_api_invoke_records(
        api_key_id: str = Query(default=None),
        api_key_name: str = Query(default=None),
        resource_type: str = Query(default=None),
        flow_id: str = Query(default=None),
        flow_name: str = Query(default=None),
        start_time: datetime = Query(default=None),
        end_time: datetime = Query(default=None),
        page_size: int = Query(default=20),
        page_num: int = Query(default=1),
        login_user: UserPayload = Depends(get_api_key_manager),
):
    flow_type = None
    if resource_type:
        if resource_type == ApiKeyResourceType.ASSISTANT.value:
            flow_type = [FlowType.ASSISTANT.value]
        elif resource_type == ApiKeyResourceType.WORKFLOW.value:
            flow_type = [FlowType.WORKFLOW.value]
        else:
            raise HTTPException(status_code=400, detail=f'Unsupported resource type: {resource_type}')

    filtered_api_key_ids = [api_key_id] if api_key_id else None
    if api_key_name:
        matched_api_keys, _ = ApiKeyDao.list(keyword=api_key_name, page=0, limit=0)
        matched_api_key_ids = {one.id for one in matched_api_keys}

        if filtered_api_key_ids:
            filtered_api_key_ids = [one for one in filtered_api_key_ids if one in matched_api_key_ids]
        else:
            filtered_api_key_ids = list(matched_api_key_ids)

        if not filtered_api_key_ids:
            return resp_200({
                'data': [],
                'total': 0,
            })

    sessions = MessageSessionDao.filter_session(
        flow_ids=[flow_id] if flow_id else None,
        api_key_ids=filtered_api_key_ids,
        flow_type=flow_type,
        flow_name=flow_name,
        start_date=start_time,
        end_date=end_time,
        source='api',
        include_delete=False,
        page=page_num,
        limit=page_size,
    )
    total = await count_api_invoke_records(
        api_key_ids=filtered_api_key_ids,
        flow_type=flow_type,
        flow_id=flow_id,
        flow_name=flow_name,
        start_time=start_time,
        end_time=end_time,
    )

    chat_ids = [one.chat_id for one in sessions]
    latest_messages = {}
    if chat_ids:
        latest_messages = {
            one.chat_id: one
            for one in ChatMessageDao.get_latest_message_by_chat_ids(chat_ids)
        }

    api_key_ids = list({one.api_key_id for one in sessions if one.api_key_id})
    api_key_name_map = {}
    for one_api_key_id in api_key_ids:
        api_key = ApiKeyDao.get_by_id(one_api_key_id)
        if api_key:
            api_key_name_map[one_api_key_id] = api_key.name

    return resp_200({
        'data': [
            {
                'chat_id': one.chat_id,
                'flow_id': one.flow_id,
                'flow_name': one.flow_name,
                'flow_type': one.flow_type,
                'source': one.source,
                'api_key_id': one.api_key_id,
                'api_key_name': api_key_name_map.get(one.api_key_id, '-'),
                'latest_message': latest_messages.get(one.chat_id),
                'create_time': one.create_time,
                'update_time': one.update_time,
            }
            for one in sessions
        ],
        'total': total,
    })


async def count_api_invoke_records(api_key_ids: list[str] = None, flow_type: list[int] = None,
                                   flow_id: str = None, flow_name: str = None,
                                   start_time: datetime = None, end_time: datetime = None) -> int:
    return await MessageSessionDao.filter_session_count(
        flow_ids=[flow_id] if flow_id else None,
        api_key_ids=api_key_ids,
        flow_type=flow_type,
        flow_name=flow_name,
        start_date=start_time,
        end_date=end_time,
        source='api',
        include_delete=False,
    )


@router.get('/stats/dashboard')
async def get_api_dashboard_stats(
        start_time: datetime = Query(default=None),
        end_time: datetime = Query(default=None),
        granularity: str = Query(default='month'),
        _login_user: UserPayload = Depends(UserPayload.get_login_user),
):
    if granularity not in {'day', 'month'}:
        raise HTTPException(status_code=400, detail=f'Unsupported granularity: {granularity}')

    date_format = '%Y-%m-%d' if granularity == 'day' else '%Y-%m'
    date_expr = func.date_format(MessageSession.create_time, date_format)

    invoke_statement = select(
        date_expr.label('date'),
        func.count(MessageSession.chat_id).label('count'),
    ).where(
        MessageSession.source == 'api',
        MessageSession.is_delete == False,  # noqa
    )
    invoke_total_statement = select(func.count(MessageSession.chat_id)).where(
        MessageSession.source == 'api',
        MessageSession.is_delete == False,  # noqa
    )

    if start_time:
        invoke_statement = invoke_statement.where(MessageSession.create_time >= start_time)
        invoke_total_statement = invoke_total_statement.where(MessageSession.create_time >= start_time)
    if end_time:
        invoke_statement = invoke_statement.where(MessageSession.create_time <= end_time)
        invoke_total_statement = invoke_total_statement.where(MessageSession.create_time <= end_time)

    invoke_statement = invoke_statement.group_by(date_expr).order_by(date_expr)

    async with get_async_db_session() as session:
        total_api_count = await session.scalar(select(func.count(ApiKey.id)))
        enabled_api_count = await session.scalar(
            select(func.count(ApiKey.id)).where(ApiKey.status == ApiKeyStatus.ENABLED.value)
        )
        invoke_total = await session.scalar(invoke_total_statement)
        invoke_rows = (await session.exec(invoke_statement)).all()

    return resp_200({
        'api_key': {
            'total': total_api_count or 0,
            'enabled': enabled_api_count or 0,
        },
        'api_invoke': {
            'total': invoke_total or 0,
            'trend': [
                {
                    'date': row[0],
                    'count': row[1],
                }
                for row in invoke_rows
            ],
        },
    })


@router.get('/stats/invoke')
async def get_api_key_invoke_stats(
        api_key_id: str = Query(default=None),
        start_time: datetime = Query(default=None),
        end_time: datetime = Query(default=None),
        _login_user: UserPayload = Depends(UserPayload.get_login_user),
):
    if api_key_id:
        # 下钻统计：统计特定 API key 在各个工作流下的调用次数
        query = select(
            MessageSession.flow_id,
            MessageSession.flow_name,
            func.count(MessageSession.chat_id).label('count')
        ).where(
            MessageSession.source == 'api',
            MessageSession.is_delete == False,  # noqa
            MessageSession.api_key_id == api_key_id
        )

        if start_time:
            query = query.where(MessageSession.create_time >= start_time)
        if end_time:
            query = query.where(MessageSession.create_time <= end_time)

        query = query.group_by(MessageSession.flow_id, MessageSession.flow_name)

        async with get_async_db_session() as session:
            rows = (await session.exec(query)).all()

        data = []
        for flow_id, flow_name, count in rows:
            data.append({
                'flow_id': flow_id,
                'name': flow_name or '未知工作流',
                'count': count
            })
        data.sort(key=lambda x: x['count'], reverse=True)
    else:
        # 第一级统计：统计所有 API key 的调用次数
        query = select(
            MessageSession.api_key_id,
            ApiKey.name,
            func.count(MessageSession.chat_id).label('count')
        ).outerjoin(
            ApiKey, MessageSession.api_key_id == ApiKey.id
        ).where(
            MessageSession.source == 'api',
            MessageSession.is_delete == False  # noqa
        )

        if start_time:
            query = query.where(MessageSession.create_time >= start_time)
        if end_time:
            query = query.where(MessageSession.create_time <= end_time)

        query = query.group_by(MessageSession.api_key_id, ApiKey.name)

        async with get_async_db_session() as session:
            rows = (await session.exec(query)).all()

        data = []
        for key_id, name, count in rows:
            if not key_id:
                display_name = '未知密钥'
            elif not name:
                display_name = f'已删除({key_id[:8]})'
            else:
                display_name = name

            data.append({
                'api_key_id': key_id,
                'name': display_name,
                'count': count
            })
        data.sort(key=lambda x: x['count'], reverse=True)

    return resp_200(data)


@router.get('/invoke/history')
async def get_api_invoke_history(
        chat_id: str = Query(...),
        flow_id: str = Query(default=None),
        page_size: int = Query(default=200),
        login_user: UserPayload = Depends(get_api_key_manager),
):
    session_info = await MessageSessionDao.async_get_one(chat_id)
    if not session_info or session_info.source != 'api':
        raise HTTPException(status_code=404, detail='API invoke record not found')
    if flow_id and session_info.flow_id != flow_id:
        raise HTTPException(status_code=404, detail='API invoke record not found')

    messages = await ChatMessageDao.aget_messages_by_chat_id(chat_id, limit=page_size)
    return resp_200(messages)


@router.post('/create')
def create_api_key(
        req: ApiKeyCreate,
        login_user: UserPayload = Depends(get_api_key_manager),
):
    validate_api_key_resources(req.resources)

    api_key = ApiKey(
        name=req.name,
        description=req.description,
        expire_time=req.expire_time,
        api_key=generate_api_key(),
        created_by=login_user.user_id,
        updated_by=login_user.user_id,
        status=ApiKeyStatus.ENABLED.value,
    )

    api_key = ApiKeyDao.create(api_key)
    ApiKeyResourceDao.replace_resources(api_key.id, req.resources)
    return resp_200(build_api_key_read(api_key))


@router.get('/{api_key_id}')
def get_api_key(
        api_key_id: str,
        login_user: UserPayload = Depends(get_api_key_manager),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')
    return resp_200(build_api_key_read(api_key))


@router.patch('/{api_key_id}')
def update_api_key(
        api_key_id: str,
        req: ApiKeyUpdate,
        login_user: UserPayload = Depends(get_api_key_manager),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')

    if req.resources is not None:
        validate_api_key_resources(req.resources)

    update_data = req.model_dump(exclude_unset=True, exclude={'resources'})
    for field, value in update_data.items():
        setattr(api_key, field, value)

    api_key.updated_by = login_user.user_id
    api_key = ApiKeyDao.update(api_key)

    if req.resources is not None:
        ApiKeyResourceDao.replace_resources(api_key.id, req.resources)

    return resp_200(build_api_key_read(api_key))


@router.delete('/{api_key_id}')
def delete_api_key(
        api_key_id: str,
        login_user: UserPayload = Depends(get_api_key_manager),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')
    ApiKeyResourceDao.replace_resources(api_key.id, [])
    ApiKeyDao.delete(api_key_id)
    return resp_200()


@router.post('/{api_key_id}/enable')
def enable_api_key(
        api_key_id: str,
        login_user: UserPayload = Depends(get_api_key_manager),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')
    api_key.status = ApiKeyStatus.ENABLED.value
    api_key.updated_by = login_user.user_id
    api_key = ApiKeyDao.update(api_key)
    return resp_200(build_api_key_read(api_key))


@router.post('/{api_key_id}/disable')
def disable_api_key(
        api_key_id: str,
        login_user: UserPayload = Depends(get_api_key_manager),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')
    api_key.status = ApiKeyStatus.DISABLED.value
    api_key.updated_by = login_user.user_id
    api_key = ApiKeyDao.update(api_key)
    return resp_200(build_api_key_read(api_key))


@router.post('/{api_key_id}/reset')
def reset_api_key(
        api_key_id: str,
        login_user: UserPayload = Depends(get_api_key_manager),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')

    api_key.api_key = generate_api_key()
    api_key.updated_by = login_user.user_id
    api_key = ApiKeyDao.update(api_key)
    return resp_200(build_api_key_read(api_key))
