from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict

from sqlalchemy import Column, DateTime, UniqueConstraint
from sqlmodel import Field, select, delete, and_, func, text

from bisheng.common.models.base import SQLModelSerializable
from bisheng.core.context.tenant import DEFAULT_TENANT_ID
from bisheng.core.database import get_sync_db_session
from bisheng.database.models.group_resource import ResourceTypeEnum


class TagBusinessTypeEnum(str, Enum):
    APPLICATION = 'application'
    KNOWLEDGE = 'knowledge'


class TagScopeEnum(str, Enum):
    SHARED = 'shared'
    PRIVATE = 'private'


class TagBase(SQLModelSerializable):
    """
    Tag Form
    """
    tenant_id: int = Field(default=DEFAULT_TENANT_ID, index=True, description='Tenant ID')
    name: Optional[str] = Field(default=None, index=True, description="Label Name")
    user_id: int = Field(default=0, description='Create UserID')
    business_type: str = Field(default=TagBusinessTypeEnum.APPLICATION.value, index=True,
                               description='Tag business type')
    business_id: str = Field(default='', index=True, description='Tag business ID')
    scope: str = Field(default=TagScopeEnum.SHARED.value, index=True, description='Tag visibility scope')
    create_time: Optional[datetime] = Field(default=None, sa_column=Column(
        DateTime, nullable=False, index=True, server_default=text('CURRENT_TIMESTAMP')), description="Creation Time")
    update_time: Optional[datetime] = Field(default=None, sa_column=Column(
        DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP')))


class Tag(TagBase, table=True):
    id: Optional[int] = Field(default=None, index=True, primary_key=True, description="Tag UniqueID")


class TagLinkBase(SQLModelSerializable):
    """
    Label Association Table
    """
    tenant_id: int = Field(default=DEFAULT_TENANT_ID, index=True, description='Tenant ID')
    tag_id: int = Field(index=True, description="labelID")
    resource_id: str = Field(description="Resource UniqueID")
    resource_type: int = Field(description="Resource Type")  # Usegroup_resource.ResourceTypeEnumEnumeration
    user_id: int = Field(default=0, description='Create UserID')
    create_time: Optional[datetime] = Field(default=None, sa_column=Column(
        DateTime, nullable=False, index=True, server_default=text('CURRENT_TIMESTAMP')), description="Creation Time")
    update_time: Optional[datetime] = Field(default=None, sa_column=Column(
        DateTime, nullable=False, server_default=text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP')))


class TagLink(TagLinkBase, table=True):
    __table_args__ = (UniqueConstraint('tenant_id', 'resource_id', 'resource_type', 'tag_id',
                                       name='resource_tag_uniq'),)
    id: Optional[int] = Field(default=None, index=True, primary_key=True, description="Tag Association UniqueID")


class TagDao(Tag):

    @classmethod
    def search_tags(cls, keyword: str = None, page: int = 0, limit: int = 0) -> List[Tag]:
        """ Get all tags by default Paginable """
        statement = select(Tag).where(Tag.business_type == TagBusinessTypeEnum.APPLICATION.value)
        if keyword:
            statement = statement.where(Tag.name.like(f'%{keyword}%'))
        if page and limit:
            statement = statement.offset((page - 1) * limit).limit(limit)

        with get_sync_db_session() as session:
            return session.exec(statement).all()

    @classmethod
    def count_tags(cls, keyword: str = None) -> int:
        """ Count the number of tags """
        statement = select(func.count(Tag.id)).where(Tag.business_type == TagBusinessTypeEnum.APPLICATION.value)
        if keyword:
            statement = statement.where(Tag.name.like(f'%{keyword}%'))
        with get_sync_db_session() as session:
            return session.scalar(statement)

    @classmethod
    def insert_tag(cls, data: Tag) -> Tag:
        """ Insert a new label data """
        with get_sync_db_session() as session:
            session.add(data)
            session.commit()
            session.refresh(data)
            return data

    @classmethod
    def delete_tag(cls, tag_id: int) -> bool:
        """ Delete a label data """
        with get_sync_db_session() as session:
            # Delete tag data
            session.exec(delete(Tag).where(Tag.id == tag_id))
            # Delete data associated with tags
            session.exec(delete(TagLink).where(TagLink.tag_id == tag_id))
            session.commit()
            return True

    @classmethod
    def get_tag_by_name(cls, name: str) -> Tag:
        """ Find tags by tag name """
        with get_sync_db_session() as session:
            statement = select(Tag).where(Tag.name == name,
                                          Tag.business_type == TagBusinessTypeEnum.APPLICATION.value)
            return session.exec(statement).first()

    @classmethod
    def get_tag_by_id(cls, tag_id: int) -> Tag:
        """ by TagIDFind Tags """
        with get_sync_db_session() as session:
            statement = select(Tag).where(Tag.id == tag_id)
            return session.exec(statement).first()

    @classmethod
    def get_tags_by_ids(cls, tag_ids: List[int]) -> List[Tag]:
        """ by TagIDFind Tags """
        with get_sync_db_session() as session:
            statement = select(Tag).where(Tag.id.in_(tag_ids))
            return session.exec(statement).all()

    @classmethod
    def get_tags_by_resource(cls, resource_type: ResourceTypeEnum | None, resource_ids: list[str]) -> Dict[
        str, List[Tag]]:
        """ Query all tags under resources """
        if resource_type is None:
            statement = select(Tag.id, Tag.name, TagLink.resource_id).join(TagLink,
                                                                           and_(
                                                                               Tag.id == TagLink.tag_id,
                                                                               TagLink.resource_id.in_(resource_ids)))
        else:
            statement = select(Tag.id, Tag.name, TagLink.resource_id).join(TagLink,
                                                                           and_(
                                                                               Tag.id == TagLink.tag_id,
                                                                               TagLink.resource_id.in_(resource_ids),
                                                                               TagLink.resource_type == resource_type.value))
        with get_sync_db_session() as session:
            result = session.exec(statement).all()
        ret = {}
        for one in result:
            if one[2] not in ret:
                ret[one[2]] = []
            ret[one[2]].append(Tag(id=one[0], name=one[1]))
        return ret

    @classmethod
    def get_tags_by_resource_batch(cls, resource_type: List[ResourceTypeEnum], resource_ids: list[str]) -> Dict[
        str, List[Tag]]:
        """ Query all tags under resources """
        with get_sync_db_session() as session:
            statement = select(Tag.id, Tag.name, TagLink.resource_id).join(TagLink,
                                                                           and_(
                                                                               Tag.id == TagLink.tag_id,
                                                                               TagLink.resource_id.in_(resource_ids),
                                                                               TagLink.resource_type.in_(
                                                                                   [x.value for x in resource_type])))
            result = session.exec(statement).all()
            ret = {}
            for one in result:
                if one[2] not in ret:
                    ret[one[2]] = []
                ret[one[2]].append(Tag(id=one[0], name=one[1]))
            return ret

    @classmethod
    def get_resources_by_tags(cls, tag_ids: List[int], resource_type: ResourceTypeEnum) -> List[TagLink]:
        """ Query all resources under tags """

        statement = select(TagLink).where(TagLink.tag_id.in_(tag_ids), TagLink.resource_type == resource_type.value)
        with get_sync_db_session() as session:
            return session.exec(statement).all()

    @classmethod
    def get_resources_by_tags_batch(cls, tag_ids: List[int], resource_type: List[ResourceTypeEnum]) -> List[TagLink]:
        """ Query all resources under tags """

        statement = select(TagLink).where(TagLink.tag_id.in_(tag_ids),
                                          TagLink.resource_type.in_([x.value for x in resource_type]))
        with get_sync_db_session() as session:
            return session.exec(statement).all()

    @classmethod
    def insert_tag_link(cls, tag_link: TagLink) -> TagLink:
        """ Insert Label Associated Data """
        with get_sync_db_session() as session:
            session.add(tag_link)
            session.commit()
            session.refresh(tag_link)
            return tag_link

    @classmethod
    def get_tag_link(cls, tag_link_id: int) -> TagLink:
        """ Associate via tagsIDFind Label Associated Data """
        with get_sync_db_session() as session:
            statement = select(TagLink).where(TagLink.id == tag_link_id)
            return session.exec(statement).first()

    @classmethod
    def delete_tag_link(cls, tag_link_id: int) -> bool:
        """ Delete tag association data """
        with get_sync_db_session() as session:
            # Delete tag association data
            session.exec(delete(TagLink).where(TagLink.id == tag_link_id))
            session.commit()
            return True

    @classmethod
    def delete_resource_tag(cls, tag_id: int, resource_id: str, resource_type: ResourceTypeEnum) -> bool:
        """ Delete tag association data """
        statement = delete(TagLink).where(
            TagLink.tag_id == tag_id,
            TagLink.resource_id == resource_id,
            TagLink.resource_type == resource_type.value
        )
        with get_sync_db_session() as session:
            # Delete tag association data
            session.exec(statement)
            session.commit()
            return True

    @classmethod
    def get_knowledge_tags(cls, knowledge_id: int, scope: TagScopeEnum,
                           user_id: int | None = None) -> List[Tag]:
        statement = select(Tag).join(
            TagLink,
            and_(
                Tag.id == TagLink.tag_id,
                TagLink.resource_type == ResourceTypeEnum.KNOWLEDGE_FILE.value,
            )
        ).where(
            Tag.business_type == TagBusinessTypeEnum.KNOWLEDGE.value,
            Tag.business_id == str(knowledge_id),
            Tag.scope == scope.value,
        ).distinct().order_by(Tag.update_time.desc())
        if scope == TagScopeEnum.PRIVATE:
            statement = statement.where(Tag.user_id == user_id)
        with get_sync_db_session() as session:
            return session.exec(statement).all()

    @classmethod
    def delete_unused_knowledge_tags_by_ids(cls, tag_ids: List[int]) -> bool:
        if not tag_ids:
            return True
        with get_sync_db_session() as session:
            knowledge_tag_ids = session.exec(select(Tag.id).where(
                Tag.id.in_(tag_ids),
                Tag.business_type == TagBusinessTypeEnum.KNOWLEDGE.value,
            )).all()
            if not knowledge_tag_ids:
                return True
            used_tag_ids = session.exec(select(TagLink.tag_id).where(
                TagLink.tag_id.in_(knowledge_tag_ids),
                TagLink.resource_type == ResourceTypeEnum.KNOWLEDGE_FILE.value,
            ).distinct()).all()
            unused_tag_ids = list(set(knowledge_tag_ids) - set(used_tag_ids))
            if unused_tag_ids:
                session.exec(delete(TagLink).where(TagLink.tag_id.in_(unused_tag_ids)))
                session.exec(delete(Tag).where(Tag.id.in_(unused_tag_ids)))
                session.commit()
            return True

    @classmethod
    def delete_unused_knowledge_tags(cls, knowledge_id: int, scope: TagScopeEnum,
                                     user_id: int | None = None) -> bool:
        statement = select(Tag.id).where(
            Tag.business_type == TagBusinessTypeEnum.KNOWLEDGE.value,
            Tag.business_id == str(knowledge_id),
            Tag.scope == scope.value,
        )
        if scope == TagScopeEnum.PRIVATE:
            statement = statement.where(Tag.user_id == user_id)

        with get_sync_db_session() as session:
            knowledge_tag_ids = session.exec(statement).all()
            if not knowledge_tag_ids:
                return True
            used_tag_ids = session.exec(select(TagLink.tag_id).where(
                TagLink.tag_id.in_(knowledge_tag_ids),
                TagLink.resource_type == ResourceTypeEnum.KNOWLEDGE_FILE.value,
            ).distinct()).all()
            unused_tag_ids = list(set(knowledge_tag_ids) - set(used_tag_ids))
            if unused_tag_ids:
                session.exec(delete(TagLink).where(TagLink.tag_id.in_(unused_tag_ids)))
                session.exec(delete(Tag).where(Tag.id.in_(unused_tag_ids)))
                session.commit()
            return True

    @classmethod
    def get_knowledge_tag_by_name(cls, knowledge_id: int, scope: TagScopeEnum,
                                  name: str, user_id: int | None = None) -> Tag | None:
        statement = select(Tag).where(
            Tag.business_type == TagBusinessTypeEnum.KNOWLEDGE.value,
            Tag.business_id == str(knowledge_id),
            Tag.scope == scope.value,
            Tag.name == name,
        )
        if scope == TagScopeEnum.PRIVATE:
            statement = statement.where(Tag.user_id == user_id)
        with get_sync_db_session() as session:
            return session.exec(statement).first()

    @classmethod
    def get_knowledge_tags_by_ids(cls, knowledge_id: int, scope: TagScopeEnum,
                                  tag_ids: List[int], user_id: int | None = None) -> List[Tag]:
        if not tag_ids:
            return []
        statement = select(Tag).where(
            Tag.id.in_(tag_ids),
            Tag.business_type == TagBusinessTypeEnum.KNOWLEDGE.value,
            Tag.business_id == str(knowledge_id),
            Tag.scope == scope.value,
        )
        if scope == TagScopeEnum.PRIVATE:
            statement = statement.where(Tag.user_id == user_id)
        with get_sync_db_session() as session:
            return session.exec(statement).all()

    @classmethod
    def get_knowledge_file_tags(cls, knowledge_id: int, scope: TagScopeEnum,
                                file_ids: List[int], user_id: int | None = None) -> Dict[str, List[Tag]]:
        if not file_ids:
            return {}
        resource_ids = [str(file_id) for file_id in file_ids]
        statement = select(Tag.id, Tag.name, Tag.scope, TagLink.resource_id).join(
            TagLink,
            and_(
                Tag.id == TagLink.tag_id,
                TagLink.resource_id.in_(resource_ids),
                TagLink.resource_type == ResourceTypeEnum.KNOWLEDGE_FILE.value,
            )
        ).where(
            Tag.business_type == TagBusinessTypeEnum.KNOWLEDGE.value,
            Tag.business_id == str(knowledge_id),
            Tag.scope == scope.value,
        )
        if scope == TagScopeEnum.PRIVATE:
            statement = statement.where(Tag.user_id == user_id)

        with get_sync_db_session() as session:
            result = session.exec(statement).all()

        ret: Dict[str, List[Tag]] = {}
        for tag_id, name, tag_scope, resource_id in result:
            ret.setdefault(resource_id, []).append(Tag(id=tag_id, name=name, scope=tag_scope))
        return ret

    @classmethod
    def get_knowledge_file_ids_by_tags(cls, knowledge_id: int, scope: TagScopeEnum,
                                       tag_ids: List[int], user_id: int | None = None) -> List[int]:
        if not tag_ids:
            return []
        statement = select(TagLink.resource_id).join(
            Tag,
            and_(
                Tag.id == TagLink.tag_id,
                Tag.business_type == TagBusinessTypeEnum.KNOWLEDGE.value,
                Tag.business_id == str(knowledge_id),
                Tag.scope == scope.value,
            )
        ).where(
            TagLink.tag_id.in_(tag_ids),
            TagLink.resource_type == ResourceTypeEnum.KNOWLEDGE_FILE.value,
        ).distinct()
        if scope == TagScopeEnum.PRIVATE:
            statement = statement.where(Tag.user_id == user_id)
        with get_sync_db_session() as session:
            result = session.exec(statement).all()
        return [int(resource_id) for resource_id in result if str(resource_id).isdigit()]

    @classmethod
    def get_knowledge_tags_by_names(cls, knowledge_id: int, scope: TagScopeEnum,
                                    names: List[str], user_id: int | None = None) -> List[Tag]:
        normalized_names = [name.strip() for name in names if name and name.strip()]
        if not normalized_names:
            return []
        statement = select(Tag).where(
            Tag.business_type == TagBusinessTypeEnum.KNOWLEDGE.value,
            Tag.business_id == str(knowledge_id),
            Tag.scope == scope.value,
            Tag.name.in_(normalized_names),
        )
        if scope == TagScopeEnum.PRIVATE:
            statement = statement.where(Tag.user_id == user_id)
        with get_sync_db_session() as session:
            return session.exec(statement).all()

    @classmethod
    def delete_knowledge_file_links(cls, file_ids: List[int]) -> bool:
        if not file_ids:
            return True
        resource_ids = [str(file_id) for file_id in file_ids]
        with get_sync_db_session() as session:
            affected_tag_ids = session.exec(select(TagLink.tag_id).where(
                TagLink.resource_id.in_(resource_ids),
                TagLink.resource_type == ResourceTypeEnum.KNOWLEDGE_FILE.value,
            )).all()
            session.exec(delete(TagLink).where(
                TagLink.resource_id.in_(resource_ids),
                TagLink.resource_type == ResourceTypeEnum.KNOWLEDGE_FILE.value,
            ))
            session.commit()
        cls.delete_unused_knowledge_tags_by_ids(affected_tag_ids)
        return True

    @classmethod
    def replace_knowledge_file_tags(cls, file_id: int, tag_ids: List[int], user_id: int) -> bool:
        with get_sync_db_session() as session:
            affected_tag_ids = session.exec(select(TagLink.tag_id).where(
                TagLink.resource_id == str(file_id),
                TagLink.resource_type == ResourceTypeEnum.KNOWLEDGE_FILE.value,
            )).all()
            session.exec(delete(TagLink).where(
                TagLink.resource_id == str(file_id),
                TagLink.resource_type == ResourceTypeEnum.KNOWLEDGE_FILE.value,
            ))
            for tag_id in tag_ids:
                session.add(TagLink(tag_id=tag_id,
                                    resource_id=str(file_id),
                                    resource_type=ResourceTypeEnum.KNOWLEDGE_FILE.value,
                                    user_id=user_id))
            session.commit()
        cls.delete_unused_knowledge_tags_by_ids(affected_tag_ids)
        return True

    @classmethod
    def append_knowledge_file_tags(cls, file_ids: List[int], tag_ids: List[int], user_id: int) -> bool:
        if not file_ids or not tag_ids:
            return True
        with get_sync_db_session() as session:
            exists = session.exec(select(TagLink.resource_id, TagLink.tag_id).where(
                TagLink.resource_id.in_([str(file_id) for file_id in file_ids]),
                TagLink.resource_type == ResourceTypeEnum.KNOWLEDGE_FILE.value,
                TagLink.tag_id.in_(tag_ids),
            )).all()
            exists_set = {(resource_id, tag_id) for resource_id, tag_id in exists}
            for file_id in file_ids:
                for tag_id in tag_ids:
                    key = (str(file_id), tag_id)
                    if key in exists_set:
                        continue
                    session.add(TagLink(tag_id=tag_id,
                                        resource_id=str(file_id),
                                        resource_type=ResourceTypeEnum.KNOWLEDGE_FILE.value,
                                        user_id=user_id))
            session.commit()
            return True
