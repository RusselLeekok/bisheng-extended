import secrets
from datetime import datetime
from enum import Enum
from typing import List, Optional

from fastapi import HTTPException, Request
from sqlalchemy import Column, DateTime, UniqueConstraint, text
from sqlmodel import Field, delete, func, select

from bisheng.common.models.base import SQLModelSerializable
from bisheng.core.database import get_sync_db_session
from bisheng.utils import generate_uuid


class ApiKeyStatus(Enum):
    ENABLED = 1
    DISABLED = 2


class ApiKeyResourceType(str, Enum):
    ASSISTANT = 'assistant'
    WORKFLOW = 'workflow'


def generate_api_key() -> str:
    return f'bk_{secrets.token_urlsafe(32)}'


class ApiKeyBase(SQLModelSerializable):
    name: str = Field(index=True)
    api_key: str = Field(unique=True, index=True)
    status: int = Field(default=ApiKeyStatus.ENABLED.value)
    description: Optional[str] = None
    expire_time: Optional[datetime] = None
    last_used_time: Optional[datetime] = None
    created_by: Optional[int] = None
    updated_by: Optional[int] = None
    create_time: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP')),
    )
    update_time: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP')),
    )


class ApiKey(ApiKeyBase, table=True):
    __tablename__ = 'api_key'
    id: str = Field(default_factory=generate_uuid, primary_key=True)


class ApiKeyResource(SQLModelSerializable, table=True):
    __tablename__ = 'api_key_resource'
    __table_args__ = (
        UniqueConstraint('api_key_id', 'resource_type', 'resource_id', name='uk_api_key_resource'),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    api_key_id: str = Field(index=True)
    resource_type: str = Field(index=True)
    resource_id: str = Field(index=True)
    create_time: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP')),
    )


class ApiKeyResourceItem(SQLModelSerializable):
    resource_type: str
    resource_id: str
    resource_name: Optional[str] = None


class ApiKeyCreate(SQLModelSerializable):
    name: str
    description: Optional[str] = None
    expire_time: Optional[datetime] = None
    resources: List[ApiKeyResourceItem] = Field(default_factory=list)


class ApiKeyUpdate(SQLModelSerializable):
    name: Optional[str] = None
    description: Optional[str] = None
    expire_time: Optional[datetime] = None
    status: Optional[int] = None
    resources: Optional[List[ApiKeyResourceItem]] = None


class ApiKeyRead(SQLModelSerializable):
    id: str
    name: str
    api_key: str
    status: int
    description: Optional[str] = None
    expire_time: Optional[datetime] = None
    last_used_time: Optional[datetime] = None
    created_by: Optional[int] = None
    updated_by: Optional[int] = None
    create_time: Optional[datetime] = None
    update_time: Optional[datetime] = None
    resources: List[ApiKeyResourceItem] = Field(default_factory=list)


class ApiKeyDao:

    @classmethod
    def create(cls, api_key: ApiKey) -> ApiKey:
        with get_sync_db_session() as session:
            session.add(api_key)
            session.commit()
            session.refresh(api_key)
            return api_key

    @classmethod
    def get_by_id(cls, api_key_id: str) -> Optional[ApiKey]:
        with get_sync_db_session() as session:
            return session.exec(select(ApiKey).where(ApiKey.id == api_key_id)).first()

    @classmethod
    def get_by_api_key(cls, api_key: str) -> Optional[ApiKey]:
        with get_sync_db_session() as session:
            return session.exec(select(ApiKey).where(ApiKey.api_key == api_key)).first()

    @classmethod
    def list(cls, keyword: str = None, page: int = 1, limit: int = 20):
        statement = select(ApiKey)
        count_statement = select(func.count(ApiKey.id))

        if keyword:
            statement = statement.where(ApiKey.name.like(f'%{keyword}%'))
            count_statement = count_statement.where(ApiKey.name.like(f'%{keyword}%'))

        statement = statement.order_by(ApiKey.create_time.desc())
        if page and limit:
            statement = statement.offset((page - 1) * limit).limit(limit)

        with get_sync_db_session() as session:
            return session.exec(statement).all(), session.scalar(count_statement)

    @classmethod
    def update(cls, api_key: ApiKey) -> ApiKey:
        with get_sync_db_session() as session:
            session.add(api_key)
            session.commit()
            session.refresh(api_key)
            return api_key

    @classmethod
    def delete(cls, api_key_id: str) -> bool:
        with get_sync_db_session() as session:
            session.exec(delete(ApiKey).where(ApiKey.id == api_key_id))
            session.commit()
            return True


class ApiKeyResourceDao:

    @classmethod
    def get_by_api_key_id(cls, api_key_id: str) -> List[ApiKeyResource]:
        with get_sync_db_session() as session:
            return session.exec(
                select(ApiKeyResource).where(ApiKeyResource.api_key_id == api_key_id)
            ).all()

    @classmethod
    def replace_resources(cls, api_key_id: str, resources: List[ApiKeyResourceItem]) -> None:
        with get_sync_db_session() as session:
            session.exec(delete(ApiKeyResource).where(ApiKeyResource.api_key_id == api_key_id))

            for item in resources or []:
                session.add(ApiKeyResource(
                    api_key_id=api_key_id,
                    resource_type=item.resource_type,
                    resource_id=item.resource_id,
                ))

            session.commit()

    @classmethod
    def has_resource(cls, api_key_id: str, resource_type: str, resource_id: str) -> bool:
        with get_sync_db_session() as session:
            return session.exec(
                select(ApiKeyResource).where(
                    ApiKeyResource.api_key_id == api_key_id,
                    ApiKeyResource.resource_type == resource_type,
                    ApiKeyResource.resource_id == resource_id,
                )
            ).first() is not None


def get_api_key_from_request(request: Request) -> str:
    api_key = request.headers.get('X-API-Key')

    authorization = request.headers.get('Authorization')
    if not api_key and authorization and authorization.lower().startswith('bearer '):
        api_key = authorization.split(' ', 1)[1]

    if not api_key:
        raise HTTPException(status_code=401, detail='API Key required')

    return api_key


def verify_api_key_resource(api_key_value: str, resource_type: str, resource_id: str) -> ApiKey:
    api_key = ApiKeyDao.get_by_api_key(api_key_value)
    if not api_key:
        raise HTTPException(status_code=401, detail='Invalid API Key')

    if api_key.status != ApiKeyStatus.ENABLED.value:
        raise HTTPException(status_code=403, detail='API Key disabled')

    if api_key.expire_time and api_key.expire_time < datetime.now():
        raise HTTPException(status_code=403, detail='API Key expired')

    if not ApiKeyResourceDao.has_resource(api_key.id, resource_type, resource_id):
        raise HTTPException(status_code=403, detail='API Key has no permission for this resource')

    if not api_key.created_by:
        raise HTTPException(status_code=403, detail='API Key owner not found')

    api_key.last_used_time = datetime.now()
    ApiKeyDao.update(api_key)

    return api_key
