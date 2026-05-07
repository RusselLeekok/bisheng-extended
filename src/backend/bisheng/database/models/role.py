from datetime import datetime
from typing import List, Optional

from sqlalchemy import Column, DateTime, text, func, delete, UniqueConstraint
from sqlmodel import Field, select

from bisheng.common.models.base import SQLModelSerializable
from bisheng.core.database import get_sync_db_session, get_async_db_session
from bisheng.database.constants import AdminRole, DefaultRole
from bisheng.database.models.role_access import RoleAccess
from bisheng.user.domain.models.user_role import UserRole


class RoleBase(SQLModelSerializable):
    role_name: str = Field(index=False, description='Frontend Display Name')
    group_id: Optional[int] = Field(default=None, index=True)
    remark: Optional[str] = Field(default=None, index=False)
    create_time: Optional[datetime] = Field(default=None, sa_column=Column(
        DateTime, nullable=False, index=True, server_default=text('CURRENT_TIMESTAMP')))
    update_time: Optional[datetime] = Field(default=None, sa_column=Column(
        DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP')))


class Role(RoleBase, table=True):
    __table_args__ = (UniqueConstraint('group_id', 'role_name', name='group_role_name_uniq'),)
    id: Optional[int] = Field(default=None, primary_key=True)


class RoleRead(RoleBase):
    id: Optional[int] = None


class RoleUpdate(RoleBase):
    role_name: Optional[str] = None
    remark: Optional[str] = None


class RoleCreate(RoleBase):
    pass


class RoleDao(RoleBase):

    @classmethod
    def get_role_by_groups(cls, group: List[int], keyword: str = None, page: int = 0, limit: int = 0) -> List[Role]:
        """
        Get a list of roles within a user group, Does not contain the System Administrator role
        params:
            group: User GroupsIDVertical
            page: Page
            limit: Listings Per Page
        return: Role List
        """
        if group:
            cls.sync_group_default_role_names(group)
        statement = select(Role).where(Role.id > AdminRole)
        if group:
            statement = statement.where(Role.group_id.in_(group))
        if keyword:
            statement = statement.filter(Role.role_name.like(f'%{keyword}%'))
        if page and limit:
            statement = statement.offset((page - 1) * limit).limit(limit)
        statement = statement.order_by(Role.create_time.desc())
        with get_sync_db_session() as session:
            return session.exec(statement).all()

    @classmethod
    def count_role_by_groups(cls, group: List[int], keyword: str = None) -> int:
        """
        Count the number of roles in the user group, the parameters are as above
        """
        statement = select(func.count(Role.id)).where(Role.id > AdminRole)
        if group:
            statement = statement.where(Role.group_id.in_(group))
        if keyword:
            statement = statement.filter(Role.role_name.like(f'%{keyword}%'))
        with get_sync_db_session() as session:
            return session.scalar(statement)

    @classmethod
    def insert_role(cls, role: RoleCreate):
        with get_sync_db_session() as session:
            session.add(role)
            session.commit()
            session.refresh(role)
            return role

    @classmethod
    def insert_default_role_for_group(cls, group_id: int, role_name: str) -> Role:
        """
        Create the default role for a new group and copy default role permissions.
        """
        with get_sync_db_session() as session:
            default_role = session.exec(select(Role).where(Role.id == DefaultRole)).first()
            remark = default_role.remark if default_role else 'Regular users'

            exist_role = session.exec(
                select(Role).where(Role.group_id == group_id, Role.role_name == role_name)
            ).first()
            if exist_role:
                return exist_role

            role = Role(role_name=role_name, remark=remark, group_id=group_id)
            session.add(role)
            session.flush()

            default_access = session.exec(select(RoleAccess).where(RoleAccess.role_id == DefaultRole)).all()
            for access in default_access:
                session.add(RoleAccess(role_id=role.id, third_id=access.third_id, type=access.type))

            session.commit()
            session.refresh(role)
            return role

    @classmethod
    def sync_group_default_role_name(cls, group_id: int, old_group_name: str, new_group_name: str) -> None:
        """
        Keep the auto-created group role name in sync with the group name.
        """
        with get_sync_db_session() as session:
            default_role = session.exec(select(Role).where(Role.id == DefaultRole)).first()
            legacy_names = {'Regular users', old_group_name}
            if default_role:
                legacy_names.add(default_role.role_name)

            role = session.exec(
                select(Role).where(Role.group_id == group_id, Role.role_name.in_(legacy_names))
            ).first()
            if not role:
                return

            exist_role = session.exec(
                select(Role).where(Role.group_id == group_id, Role.role_name == new_group_name, Role.id != role.id)
            ).first()
            if exist_role:
                return

            role.role_name = new_group_name
            session.add(role)
            session.commit()

    @classmethod
    def sync_group_default_role_names(cls, group_ids: List[int]) -> None:
        """
        Repair legacy group default roles and create missing ones.
        """
        from bisheng.database.models.group import DefaultGroup, Group

        with get_sync_db_session() as session:
            default_role = session.exec(select(Role).where(Role.id == DefaultRole)).first()
            legacy_names = {'Regular users'}
            if default_role:
                legacy_names.add(default_role.role_name)
            default_access = session.exec(select(RoleAccess).where(RoleAccess.role_id == DefaultRole)).all()

            groups = session.exec(
                select(Group).where(Group.id.in_(group_ids), Group.id != DefaultGroup)
            ).all()
            for group in groups:
                exist_group_role = session.exec(
                    select(Role).where(Role.group_id == group.id, Role.role_name == group.group_name)
                ).first()
                if exist_group_role:
                    continue

                role = session.exec(
                    select(Role).where(Role.group_id == group.id, Role.role_name.in_(legacy_names))
                ).first()
                if role:
                    role.role_name = group.group_name
                    session.add(role)
                    continue

                role = Role(
                    role_name=group.group_name,
                    remark=default_role.remark if default_role else 'Regular users',
                    group_id=group.id,
                )
                session.add(role)
                session.flush()
                for access in default_access:
                    session.add(RoleAccess(role_id=role.id, third_id=access.third_id, type=access.type))
            session.commit()

    @classmethod
    def delete_role(cls, role_id: int):
        with get_sync_db_session() as session:
            session.exec(delete(Role).where(Role.id == role_id))
            session.exec(delete(UserRole).where(UserRole.role_id == role_id))
            session.exec(delete(RoleAccess).where(RoleAccess.role_id == role_id))
            session.commit()

    @classmethod
    def get_role_by_ids(cls, role_ids: List[int]) -> List[Role]:
        with get_sync_db_session() as session:
            return session.query(Role).filter(Role.id.in_(role_ids)).all()

    @classmethod
    def get_role_by_id(cls, role_id: int) -> Role:
        with get_sync_db_session() as session:
            return session.query(Role).filter(Role.id == role_id).first()

    @classmethod
    def get_group_default_roles(cls, group_ids: List[int]) -> List[Role]:
        if not group_ids:
            return []
        cls.sync_group_default_role_names(group_ids)
        with get_sync_db_session() as session:
            from bisheng.database.models.group import Group

            groups = session.exec(select(Group).where(Group.id.in_(group_ids))).all()
            roles = session.exec(select(Role).where(Role.group_id.in_(group_ids)).order_by(Role.id)).all()
            roles_by_group = {}
            for role in roles:
                roles_by_group.setdefault(role.group_id, []).append(role)

            result = []
            for group in groups:
                group_roles = roles_by_group.get(group.id, [])
                default_role = next((role for role in group_roles if role.role_name == group.group_name), None)
                if not default_role and group_roles:
                    default_role = group_roles[0]
                if default_role:
                    result.append(default_role)
            return result

    @classmethod
    async def aget_group_default_roles(cls, group_ids: List[int]) -> List[Role]:
        if not group_ids:
            return []
        cls.sync_group_default_role_names(group_ids)
        from bisheng.database.models.group import Group

        async with get_async_db_session() as session:
            groups = (await session.exec(select(Group).where(Group.id.in_(group_ids)))).all()
            roles = (await session.exec(select(Role).where(Role.group_id.in_(group_ids)).order_by(Role.id))).all()
            roles_by_group = {}
            for role in roles:
                roles_by_group.setdefault(role.group_id, []).append(role)

            result = []
            for group in groups:
                group_roles = roles_by_group.get(group.id, [])
                default_role = next((role for role in group_roles if role.role_name == group.group_name), None)
                if not default_role and group_roles:
                    default_role = group_roles[0]
                if default_role:
                    result.append(default_role)
            return result

    @classmethod
    async def aget_role_by_id(cls, role_id: int) -> Role:
        async with get_async_db_session() as session:
            result = await session.execute(select(Role).where(Role.id == role_id))
            return result.scalars().first()

    @classmethod
    def delete_role_by_group_id(cls, group_id: int):
        """
        Delete all roles under the grouping and clean up the corresponding roles for the user
        """
        with get_sync_db_session() as session:
            role_ids = session.exec(select(Role.id).where(Role.group_id == group_id)).all()
            if role_ids:
                session.exec(delete(UserRole).where(UserRole.role_id.in_(role_ids)))
                session.exec(delete(RoleAccess).where(RoleAccess.role_id.in_(role_ids)))
                session.exec(delete(Role).where(Role.id.in_(role_ids)))
            session.commit()
