from datetime import datetime
from typing import Optional, List

from sqlalchemy import Column, DateTime, UniqueConstraint, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlmodel import Field, select, delete, col, func

from bisheng.common.models.base import SQLModelSerializable
from bisheng.core.database import get_sync_db_session


class KnowledgeFolderBase(SQLModelSerializable):
    knowledge_id: int = Field(index=True)
    name: str = Field(max_length=200, index=True)
    full_path: str = Field(max_length=512, index=True)
    parent_path: str = Field(default='', max_length=512, index=True)
    level: int = Field(default=0, index=True)
    user_id: Optional[int] = Field(default=None, index=True)
    user_name: Optional[str] = Field(default=None, index=True)
    create_time: Optional[datetime] = Field(default=None, sa_column=Column(
        DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP')))
    update_time: Optional[datetime] = Field(default=None, sa_column=Column(
        DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP')))


class KnowledgeFolder(KnowledgeFolderBase, table=True):
    __table_args__ = (UniqueConstraint('knowledge_id', 'full_path', name='uk_knowledge_folder_path'),)
    id: Optional[int] = Field(default=None, primary_key=True)


class KnowledgeFolderDao(KnowledgeFolder):
    @staticmethod
    def _is_missing_table_error(exc: Exception) -> bool:
        error_text = str(exc).lower()
        return (
            'knowledgefolder' in error_text
            and (
                "doesn't exist" in error_text
                or 'does not exist' in error_text
                or 'no such table' in error_text
                or 'undefined table' in error_text
            )
        )

    @classmethod
    def list_by_parent(cls, knowledge_id: int, parent_path: str) -> List[KnowledgeFolder]:
        parent_path = cls.normalize_path(parent_path)
        try:
            with get_sync_db_session() as session:
                statement = select(KnowledgeFolder).where(
                    KnowledgeFolder.knowledge_id == knowledge_id,
                    KnowledgeFolder.parent_path == parent_path,
                ).order_by(KnowledgeFolder.name.asc())
                return session.exec(statement).all()
        except (OperationalError, ProgrammingError) as exc:
            if cls._is_missing_table_error(exc):
                return []
            raise

    @classmethod
    def get_by_path(cls, knowledge_id: int, full_path: str) -> Optional[KnowledgeFolder]:
        full_path = cls.normalize_path(full_path)
        try:
            with get_sync_db_session() as session:
                statement = select(KnowledgeFolder).where(
                    KnowledgeFolder.knowledge_id == knowledge_id,
                    KnowledgeFolder.full_path == full_path,
                )
                return session.exec(statement).first()
        except (OperationalError, ProgrammingError) as exc:
            if cls._is_missing_table_error(exc):
                return None
            raise

    @classmethod
    def add_folder(cls, folder: KnowledgeFolder) -> KnowledgeFolder:
        with get_sync_db_session() as session:
            session.add(folder)
            session.commit()
            session.refresh(folder)
            return folder

    @classmethod
    def delete_paths(cls, knowledge_id: int, paths: List[str]) -> None:
        if not paths:
            return
        with get_sync_db_session() as session:
            session.exec(delete(KnowledgeFolder).where(
                KnowledgeFolder.knowledge_id == knowledge_id,
                col(KnowledgeFolder.full_path).in_(paths),
            ))
            session.commit()

    @classmethod
    def list_descendants(cls, knowledge_id: int, folder_path: str) -> List[KnowledgeFolder]:
        folder_path = cls.normalize_path(folder_path)
        try:
            with get_sync_db_session() as session:
                statement = select(KnowledgeFolder).where(
                    KnowledgeFolder.knowledge_id == knowledge_id,
                    (KnowledgeFolder.full_path == folder_path)
                    | (KnowledgeFolder.full_path.like(f'{folder_path}/%')),
                )
                return session.exec(statement).all()
        except (OperationalError, ProgrammingError) as exc:
            if cls._is_missing_table_error(exc):
                return []
            raise

    @classmethod
    def count_by_path(cls, knowledge_id: int, full_path: str) -> int:
        full_path = cls.normalize_path(full_path)
        try:
            with get_sync_db_session() as session:
                statement = select(func.count(KnowledgeFolder.id)).where(
                    KnowledgeFolder.knowledge_id == knowledge_id,
                    KnowledgeFolder.full_path == full_path,
                )
                return session.scalar(statement) or 0
        except (OperationalError, ProgrammingError) as exc:
            if cls._is_missing_table_error(exc):
                return 0
            raise

    @classmethod
    def rename_folder(cls, knowledge_id: int, old_path: str, new_name: str) -> None:
        old_path = cls.normalize_path(old_path)
        new_name = (new_name or '').strip()
        if not old_path or not new_name:
            return
        parts = cls.split_path(old_path)
        parts[-1] = new_name
        new_path = '/'.join(parts)
        parent_path = '/'.join(parts[:-1])

        descendants = cls.list_descendants(knowledge_id, old_path)
        with get_sync_db_session() as session:
            for folder in descendants:
                folder.full_path = new_path + folder.full_path[len(old_path):]
                if folder.full_path == new_path:
                    folder.name = new_name
                    folder.parent_path = parent_path
                    folder.level = len(parts) - 1
                else:
                    folder.parent_path = '/'.join(cls.split_path(folder.full_path)[:-1])
                    folder.level = len(cls.split_path(folder.full_path)) - 1
                session.add(folder)
            session.commit()

    @classmethod
    def move_folders(cls, knowledge_id: int, source_folder_paths: list[str], target_path: str) -> None:
        target_path = cls.normalize_path(target_path)
        with get_sync_db_session() as session:
            for source_path in source_folder_paths:
                source_path = cls.normalize_path(source_path)
                if not source_path:
                    continue
                folder_name = source_path.split('/')[-1]
                new_base_path = f'{target_path}/{folder_name}' if target_path else folder_name
                descendants = session.exec(select(KnowledgeFolder).where(
                    KnowledgeFolder.knowledge_id == knowledge_id,
                    (KnowledgeFolder.full_path == source_path)
                    | (KnowledgeFolder.full_path.like(f'{source_path}/%')),
                )).all()
                for folder in descendants:
                    folder.full_path = new_base_path + folder.full_path[len(source_path):]
                    path_parts = cls.split_path(folder.full_path)
                    folder.name = path_parts[-1]
                    folder.parent_path = '/'.join(path_parts[:-1])
                    folder.level = len(path_parts) - 1
                    session.add(folder)
            session.commit()

    @staticmethod
    def normalize_path(path: str | None) -> str:
        return (path or '').strip('/')

    @staticmethod
    def split_path(path: str | None) -> list[str]:
        return [part for part in KnowledgeFolderDao.normalize_path(path).split('/') if part]
