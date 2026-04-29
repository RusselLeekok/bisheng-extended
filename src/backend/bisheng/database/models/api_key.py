import secrets
from datetime import datetime
from enum import Enum
from typing import Optional

from sqlalchemy import Column, DateTime, text
from sqlmodel import Field, delete, func, select

from bisheng.common.models.base import SQLModelSerializable
from bisheng.core.database import get_sync_db_session
from bisheng.utils import generate_uuid


class ApiKeyStatus(Enum):
    ENABLED = 1
    DISABLED = 2


def generate_api_key() -> str:
    return f"bk_{secrets.token_urlsafe(32)}"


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


class ApiKeyCreate(SQLModelSerializable):
    name: str
    description: Optional[str] = None
    expire_time: Optional[datetime] = None


class ApiKeyUpdate(SQLModelSerializable):
    name: Optional[str] = None
    description: Optional[str] = None
    expire_time: Optional[datetime] = None
    status: Optional[int] = None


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
