from datetime import datetime
from typing import Dict, Optional

from sqlalchemy import Column, DateTime, UniqueConstraint, text
from sqlmodel import JSON, Field, select

from bisheng.common.models.base import SQLModelSerializable
from bisheng.core.database import get_async_db_session


class ShareThemeConfig(SQLModelSerializable, table=True):
    __tablename__ = 'share_theme_config'
    __table_args__ = (
        UniqueConstraint('resource_type', 'resource_id', name='uk_share_theme_resource'),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    resource_type: str = Field(index=True)
    resource_id: str = Field(index=True)
    theme_config: Dict = Field(default_factory=dict, sa_column=Column(JSON))
    created_by: Optional[int] = Field(default=None)
    updated_by: Optional[int] = Field(default=None)
    create_time: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP')),
    )
    update_time: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP')),
    )


class ShareThemeConfigDao:

    @classmethod
    async def get_by_resource(cls, resource_type: str, resource_id: str) -> Optional[ShareThemeConfig]:
        async with get_async_db_session() as session:
            statement = select(ShareThemeConfig).where(
                ShareThemeConfig.resource_type == resource_type,
                ShareThemeConfig.resource_id == resource_id,
            )
            result = await session.exec(statement)
            return result.first()

    @classmethod
    async def upsert(cls,
                     resource_type: str,
                     resource_id: str,
                     theme_config: Dict,
                     user_id: int) -> ShareThemeConfig:
        async with get_async_db_session() as session:
            statement = select(ShareThemeConfig).where(
                ShareThemeConfig.resource_type == resource_type,
                ShareThemeConfig.resource_id == resource_id,
            )
            result = await session.exec(statement)
            config = result.first()
            if config:
                config.theme_config = theme_config
                config.updated_by = user_id
            else:
                config = ShareThemeConfig(
                    resource_type=resource_type,
                    resource_id=resource_id,
                    theme_config=theme_config,
                    created_by=user_id,
                    updated_by=user_id,
                )

            session.add(config)
            await session.commit()
            await session.refresh(config)
            return config
