from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger

from bisheng.api.v1.schemas import resp_200
from bisheng.common.dependencies.user_deps import UserPayload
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
from bisheng.database.models.role_access import WebMenuResource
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
