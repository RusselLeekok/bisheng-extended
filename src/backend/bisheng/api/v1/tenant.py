from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from bisheng.api.v1.schemas import resp_200
from bisheng.common.errcode.http_error import UnAuthorizedError
from bisheng.core.context.tenant import DEFAULT_TENANT_ID, set_current_tenant_id
from bisheng.database.models.tenant import (
    TenantCreate,
    TenantDao,
    TenantUpdate,
    UserTenantCreate,
    UserTenantDao,
)
from bisheng.user.domain.models.user import UserDao
from bisheng.user.domain.services.auth import AuthJwt, LoginUser


router = APIRouter(prefix='/tenant', tags=['Tenant'])


def _ensure_admin(login_user: LoginUser) -> None:
    if not login_user.is_admin():
        raise UnAuthorizedError.http_exception()


@router.get('/mine', status_code=200)
async def list_my_tenants(login_user: LoginUser = Depends(LoginUser.get_login_user)):
    tenants = UserTenantDao.list_user_tenant_details(login_user.user_id)
    return resp_200({
        'current_tenant_id': login_user.tenant_id,
        'data': tenants,
    })


@router.get('/current', status_code=200)
async def get_current_tenant(login_user: LoginUser = Depends(LoginUser.get_login_user)):
    tenant = TenantDao.get_tenant(login_user.tenant_id)
    if not tenant:
        tenant = TenantDao.get_default_tenant()
    return resp_200({
        'current_tenant_id': login_user.tenant_id,
        'tenant': tenant,
    })


@router.post('/switch', status_code=200)
async def switch_tenant(*,
                        tenant_id: int = Body(embed=True),
                        login_user: LoginUser = Depends(LoginUser.get_login_user),
                        auth_jwt: AuthJwt = Depends()):
    tenant = TenantDao.get_tenant(tenant_id)
    if not tenant or tenant.status != 'active':
        raise HTTPException(status_code=404, detail='Tenant not found or inactive')

    user_tenant = UserTenantDao.get_user_tenant(login_user.user_id, tenant_id)
    if tenant_id != DEFAULT_TENANT_ID and (not user_tenant or user_tenant.status != 'active'):
        raise UnAuthorizedError.http_exception()

    user = UserDao.get_user(login_user.user_id)
    if not user:
        raise HTTPException(status_code=404, detail='User not found')

    set_current_tenant_id(tenant_id)
    UserTenantDao.touch_last_access(login_user.user_id, tenant_id)
    access_token = LoginUser.create_access_token(user, auth_jwt=auth_jwt, tenant_id=tenant_id)
    LoginUser.set_access_cookies(access_token, auth_jwt)
    return resp_200({
        'access_token': access_token,
        'refresh_token': access_token,
        'tenant_id': tenant_id,
    })


@router.get('/list', status_code=200)
async def list_tenants(*,
                       keyword: Optional[str] = None,
                       page: int = Query(default=1, ge=1),
                       limit: int = Query(default=20, ge=1),
                       login_user: LoginUser = Depends(LoginUser.get_login_user)):
    _ensure_admin(login_user)
    tenants, total = TenantDao.list_tenants(keyword=keyword, page=page, limit=limit)
    return resp_200({'data': tenants, 'total': total})


@router.post('/create', status_code=200)
async def create_tenant(*,
                        tenant: TenantCreate,
                        login_user: LoginUser = Depends(LoginUser.get_login_user)):
    _ensure_admin(login_user)
    if TenantDao.get_tenant_by_code(tenant.tenant_code):
        raise HTTPException(status_code=400, detail='Tenant code already exists')
    db_tenant = TenantDao.create_tenant(tenant)
    return resp_200(db_tenant)


@router.patch('/{tenant_id}', status_code=200)
async def update_tenant(*,
                        tenant_id: int,
                        tenant: TenantUpdate,
                        login_user: LoginUser = Depends(LoginUser.get_login_user)):
    _ensure_admin(login_user)
    if tenant_id == DEFAULT_TENANT_ID and tenant.status and tenant.status != 'active':
        raise HTTPException(status_code=400, detail='Default tenant cannot be disabled')
    db_tenant = TenantDao.update_tenant(tenant_id, tenant)
    if not db_tenant:
        raise HTTPException(status_code=404, detail='Tenant not found')
    return resp_200(db_tenant)


@router.get('/{tenant_id}/users', status_code=200)
async def list_tenant_users(*,
                            tenant_id: int,
                            login_user: LoginUser = Depends(LoginUser.get_login_user)):
    _ensure_admin(login_user)
    user_tenants = UserTenantDao.list_by_tenant(tenant_id)
    user_ids = [one.user_id for one in user_tenants]
    users = UserDao.get_user_by_ids(user_ids) if user_ids else []
    user_map = {user.user_id: user for user in users}
    data = []
    for user_tenant in user_tenants:
        user = user_map.get(user_tenant.user_id)
        data.append({
            'user_id': user_tenant.user_id,
            'user_name': user.user_name if user else '',
            'tenant_id': user_tenant.tenant_id,
            'is_default': user_tenant.is_default,
            'status': user_tenant.status,
            'last_access_time': user_tenant.last_access_time,
            'join_time': user_tenant.join_time,
        })
    return resp_200({'data': data, 'total': len(data)})


@router.post('/{tenant_id}/users', status_code=200)
async def add_tenant_users(*,
                           tenant_id: int,
                           data: UserTenantCreate,
                           login_user: LoginUser = Depends(LoginUser.get_login_user)):
    _ensure_admin(login_user)
    tenant = TenantDao.get_tenant(tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail='Tenant not found')
    users = UserDao.get_user_by_ids(data.user_ids)
    exist_user_ids = {user.user_id for user in users}
    missing_user_ids = [user_id for user_id in data.user_ids if user_id not in exist_user_ids]
    if missing_user_ids:
        raise HTTPException(status_code=404, detail=f'Users not found: {missing_user_ids}')
    user_tenants = UserTenantDao.add_users_to_tenant(tenant_id, data.user_ids, data.is_default)
    return resp_200({'data': user_tenants, 'total': len(user_tenants)})


@router.delete('/{tenant_id}/users/{user_id}', status_code=200)
async def remove_tenant_user(*,
                             tenant_id: int,
                             user_id: int,
                             login_user: LoginUser = Depends(LoginUser.get_login_user)):
    _ensure_admin(login_user)
    if tenant_id == DEFAULT_TENANT_ID:
        raise HTTPException(status_code=400, detail='Cannot remove user from default tenant')
    removed = UserTenantDao.remove_user_from_tenant(tenant_id, user_id)
    return resp_200({'removed': removed})
