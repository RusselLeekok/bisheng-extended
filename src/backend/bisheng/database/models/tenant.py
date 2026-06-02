from datetime import datetime
from typing import List, Optional

from sqlalchemy import Column, DateTime, Integer, String, UniqueConstraint, text
from sqlmodel import Field, select

from bisheng.common.models.base import SQLModelSerializable
from bisheng.core.context.tenant import (
    DEFAULT_TENANT_CODE,
    DEFAULT_TENANT_ID,
    DEFAULT_TENANT_NAME,
    bypass_tenant_filter,
)
from bisheng.core.database import get_async_db_session, get_sync_db_session


class Tenant(SQLModelSerializable, table=True):
    __tablename__ = 'tenant'

    id: Optional[int] = Field(default=None, sa_column=Column(Integer, primary_key=True, autoincrement=True))
    tenant_code: str = Field(sa_column=Column(String(64), nullable=False, unique=True, index=True))
    tenant_name: str = Field(sa_column=Column(String(128), nullable=False))
    status: str = Field(default='active', sa_column=Column(String(16), nullable=False, server_default='active',
                                                           index=True))
    create_time: Optional[datetime] = Field(default=None, sa_column=Column(
        DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP')))
    update_time: Optional[datetime] = Field(default=None, sa_column=Column(
        DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP')))


class UserTenant(SQLModelSerializable, table=True):
    __tablename__ = 'user_tenant'
    __table_args__ = (
        UniqueConstraint('user_id', 'tenant_id', name='uk_user_tenant'),
    )

    id: Optional[int] = Field(default=None, sa_column=Column(Integer, primary_key=True, autoincrement=True))
    user_id: int = Field(index=True)
    tenant_id: int = Field(default=DEFAULT_TENANT_ID, index=True)
    is_default: int = Field(default=1)
    status: str = Field(default='active', sa_column=Column(String(16), nullable=False, server_default='active'))
    last_access_time: Optional[datetime] = Field(default=None, sa_column=Column(DateTime, nullable=True))
    join_time: Optional[datetime] = Field(default=None, sa_column=Column(
        DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP')))


class TenantCreate(SQLModelSerializable):
    tenant_code: str = Field(min_length=1, max_length=64)
    tenant_name: str = Field(min_length=1, max_length=128)
    status: str = Field(default='active')


class TenantUpdate(SQLModelSerializable):
    tenant_name: Optional[str] = Field(default=None, max_length=128)
    status: Optional[str] = Field(default=None)


class UserTenantCreate(SQLModelSerializable):
    user_ids: List[int]
    is_default: int = Field(default=0)


class TenantDao:

    @classmethod
    async def ensure_default_tenant(cls) -> Tenant:
        async with get_async_db_session() as session:
            result = await session.exec(select(Tenant).where(Tenant.id == DEFAULT_TENANT_ID))
            tenant = result.first()
            if tenant:
                return tenant

            tenant = Tenant(id=DEFAULT_TENANT_ID,
                            tenant_code=DEFAULT_TENANT_CODE,
                            tenant_name=DEFAULT_TENANT_NAME,
                            status='active')
            session.add(tenant)
            await session.commit()
            await session.refresh(tenant)
            return tenant

    @classmethod
    def get_default_tenant(cls) -> Optional[Tenant]:
        with get_sync_db_session() as session:
            return session.exec(select(Tenant).where(Tenant.id == DEFAULT_TENANT_ID)).first()

    @classmethod
    def get_tenant(cls, tenant_id: int) -> Optional[Tenant]:
        with get_sync_db_session() as session:
            return session.exec(select(Tenant).where(Tenant.id == tenant_id)).first()

    @classmethod
    def get_tenant_by_code(cls, tenant_code: str) -> Optional[Tenant]:
        with get_sync_db_session() as session:
            return session.exec(select(Tenant).where(Tenant.tenant_code == tenant_code)).first()

    @classmethod
    def list_tenants(cls, keyword: str = None, page: int = 1, limit: int = 20) -> tuple[List[Tenant], int]:
        statement = select(Tenant)
        count_statement = select(Tenant.id)
        if keyword:
            statement = statement.where(Tenant.tenant_name.like(f'%{keyword}%'))
            count_statement = count_statement.where(Tenant.tenant_name.like(f'%{keyword}%'))
        statement = statement.order_by(Tenant.id.asc())
        if page and limit:
            statement = statement.offset((page - 1) * limit).limit(limit)
        with get_sync_db_session() as session:
            tenants = session.exec(statement).all()
            total = len(session.exec(count_statement).all())
            return tenants, total

    @classmethod
    def create_tenant(cls, tenant: TenantCreate) -> Tenant:
        with get_sync_db_session() as session:
            db_tenant = Tenant.model_validate(tenant)
            session.add(db_tenant)
            session.commit()
            session.refresh(db_tenant)
            return db_tenant

    @classmethod
    def update_tenant(cls, tenant_id: int, tenant: TenantUpdate) -> Optional[Tenant]:
        with get_sync_db_session() as session:
            db_tenant = session.exec(select(Tenant).where(Tenant.id == tenant_id)).first()
            if not db_tenant:
                return None
            if tenant.tenant_name is not None:
                db_tenant.tenant_name = tenant.tenant_name
            if tenant.status is not None:
                db_tenant.status = tenant.status
            session.add(db_tenant)
            session.commit()
            session.refresh(db_tenant)
            return db_tenant


class UserTenantDao:

    @classmethod
    async def ensure_user_default_tenant(cls, user_id: int) -> UserTenant:
        with bypass_tenant_filter():
            async with get_async_db_session() as session:
                result = await session.exec(select(UserTenant).where(
                    UserTenant.user_id == user_id,
                    UserTenant.tenant_id == DEFAULT_TENANT_ID,
                ))
                user_tenant = result.first()
                if user_tenant:
                    return user_tenant

                user_tenant = UserTenant(user_id=user_id,
                                         tenant_id=DEFAULT_TENANT_ID,
                                         is_default=1,
                                         status='active')
                session.add(user_tenant)
                await session.commit()
                await session.refresh(user_tenant)
                return user_tenant

    @classmethod
    def get_user_tenant(cls, user_id: int, tenant_id: int) -> Optional[UserTenant]:
        with bypass_tenant_filter():
            with get_sync_db_session() as session:
                return session.exec(select(UserTenant).where(
                    UserTenant.user_id == user_id,
                    UserTenant.tenant_id == tenant_id,
                )).first()

    @classmethod
    def list_by_user(cls, user_id: int, active_only: bool = True) -> List[UserTenant]:
        statement = select(UserTenant).where(UserTenant.user_id == user_id)
        if active_only:
            statement = statement.where(UserTenant.status == 'active')
        with bypass_tenant_filter():
            with get_sync_db_session() as session:
                return session.exec(statement.order_by(UserTenant.is_default.desc(), UserTenant.tenant_id.asc())).all()

    @classmethod
    def list_user_tenant_details(cls, user_id: int, active_only: bool = True) -> List[dict]:
        user_tenants = cls.list_by_user(user_id, active_only=active_only)
        tenant_ids = [one.tenant_id for one in user_tenants]
        if not tenant_ids:
            return []
        with get_sync_db_session() as session:
            tenants = session.exec(select(Tenant).where(Tenant.id.in_(tenant_ids))).all()
        tenant_map = {tenant.id: tenant for tenant in tenants}
        return [
            {
                'tenant_id': user_tenant.tenant_id,
                'tenant_code': tenant_map[user_tenant.tenant_id].tenant_code,
                'tenant_name': tenant_map[user_tenant.tenant_id].tenant_name,
                'tenant_status': tenant_map[user_tenant.tenant_id].status,
                'is_default': user_tenant.is_default,
                'status': user_tenant.status,
                'last_access_time': user_tenant.last_access_time,
                'join_time': user_tenant.join_time,
            }
            for user_tenant in user_tenants
            if user_tenant.tenant_id in tenant_map
        ]

    @classmethod
    def list_by_tenant(cls, tenant_id: int, active_only: bool = False) -> List[UserTenant]:
        statement = select(UserTenant).where(UserTenant.tenant_id == tenant_id)
        if active_only:
            statement = statement.where(UserTenant.status == 'active')
        with bypass_tenant_filter():
            with get_sync_db_session() as session:
                return session.exec(statement.order_by(UserTenant.user_id.asc())).all()

    @classmethod
    def add_users_to_tenant(cls, tenant_id: int, user_ids: List[int], is_default: int = 0) -> List[UserTenant]:
        with bypass_tenant_filter():
            with get_sync_db_session() as session:
                existing = session.exec(select(UserTenant).where(
                    UserTenant.tenant_id == tenant_id,
                    UserTenant.user_id.in_(user_ids),
                )).all()
                existing_map = {one.user_id: one for one in existing}
                result = []
                for user_id in user_ids:
                    user_tenant = existing_map.get(user_id)
                    if user_tenant:
                        user_tenant.status = 'active'
                        user_tenant.is_default = is_default or user_tenant.is_default
                    else:
                        user_tenant = UserTenant(user_id=user_id,
                                                 tenant_id=tenant_id,
                                                 is_default=is_default,
                                                 status='active')
                    session.add(user_tenant)
                    result.append(user_tenant)
                session.commit()
                for user_tenant in result:
                    session.refresh(user_tenant)
                return result

    @classmethod
    def remove_user_from_tenant(cls, tenant_id: int, user_id: int) -> bool:
        with bypass_tenant_filter():
            with get_sync_db_session() as session:
                user_tenant = session.exec(select(UserTenant).where(
                    UserTenant.tenant_id == tenant_id,
                    UserTenant.user_id == user_id,
                )).first()
                if not user_tenant:
                    return False
                user_tenant.status = 'inactive'
                session.add(user_tenant)
                session.commit()
                return True

    @classmethod
    def touch_last_access(cls, user_id: int, tenant_id: int) -> None:
        with bypass_tenant_filter():
            with get_sync_db_session() as session:
                user_tenant = session.exec(select(UserTenant).where(
                    UserTenant.user_id == user_id,
                    UserTenant.tenant_id == tenant_id,
                )).first()
                if not user_tenant:
                    return
                user_tenant.last_access_time = datetime.now()
                session.add(user_tenant)
                session.commit()
