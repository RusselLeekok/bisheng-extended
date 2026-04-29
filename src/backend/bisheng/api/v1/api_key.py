from fastapi import APIRouter, Depends, HTTPException, Query

from bisheng.api.v1.schemas import resp_200
from bisheng.common.dependencies.user_deps import UserPayload
from bisheng.database.models.api_key import (
    ApiKey,
    ApiKeyCreate,
    ApiKeyDao,
    ApiKeyRead,
    ApiKeyStatus,
    ApiKeyUpdate,
    generate_api_key,
)

router = APIRouter(prefix='/api_key', tags=['ApiKey'])


@router.get('/list')
def list_api_keys(
        name: str = Query(default=None),
        page_size: int = Query(default=20),
        page_num: int = Query(default=1),
        login_user: UserPayload = Depends(UserPayload.get_admin_user),
):
    data, total = ApiKeyDao.list(keyword=name, page=page_num, limit=page_size)
    return resp_200({
        'data': [ApiKeyRead.model_validate(one) for one in data],
        'total': total,
    })


@router.post('/create')
def create_api_key(
        req: ApiKeyCreate,
        login_user: UserPayload = Depends(UserPayload.get_admin_user),
):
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
    return resp_200(ApiKeyRead.model_validate(api_key))


@router.get('/{api_key_id}')
def get_api_key(
        api_key_id: str,
        login_user: UserPayload = Depends(UserPayload.get_admin_user),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')
    return resp_200(ApiKeyRead.model_validate(api_key))


@router.patch('/{api_key_id}')
def update_api_key(
        api_key_id: str,
        req: ApiKeyUpdate,
        login_user: UserPayload = Depends(UserPayload.get_admin_user),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')

    update_data = req.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(api_key, field, value)

    api_key.updated_by = login_user.user_id
    api_key = ApiKeyDao.update(api_key)
    return resp_200(ApiKeyRead.model_validate(api_key))


@router.delete('/{api_key_id}')
def delete_api_key(
        api_key_id: str,
        login_user: UserPayload = Depends(UserPayload.get_admin_user),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')
    ApiKeyDao.delete(api_key_id)
    return resp_200()


@router.post('/{api_key_id}/enable')
def enable_api_key(
        api_key_id: str,
        login_user: UserPayload = Depends(UserPayload.get_admin_user),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')
    api_key.status = ApiKeyStatus.ENABLED.value
    api_key.updated_by = login_user.user_id
    api_key = ApiKeyDao.update(api_key)
    return resp_200(ApiKeyRead.model_validate(api_key))


@router.post('/{api_key_id}/disable')
def disable_api_key(
        api_key_id: str,
        login_user: UserPayload = Depends(UserPayload.get_admin_user),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')
    api_key.status = ApiKeyStatus.DISABLED.value
    api_key.updated_by = login_user.user_id
    api_key = ApiKeyDao.update(api_key)
    return resp_200(ApiKeyRead.model_validate(api_key))


@router.post('/{api_key_id}/reset')
def reset_api_key(
        api_key_id: str,
        login_user: UserPayload = Depends(UserPayload.get_admin_user),
):
    api_key = ApiKeyDao.get_by_id(api_key_id)
    if not api_key:
        raise HTTPException(status_code=404, detail='API Key not found')

    api_key.api_key = generate_api_key()
    api_key.updated_by = login_user.user_id
    api_key = ApiKeyDao.update(api_key)
    return resp_200(ApiKeyRead.model_validate(api_key))
