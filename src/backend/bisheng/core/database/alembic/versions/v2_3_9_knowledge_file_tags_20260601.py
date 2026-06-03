"""add knowledge file tags

Revision ID: v2_3_9_knowledge_tags_20260601
Revises: v2_3_8_default_tenant_20260601
Create Date: 2026-06-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'v2_3_9_knowledge_tags_20260601'
down_revision: Union[str, Sequence[str], None] = 'v2_3_8_default_tenant_20260601'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _inspector():
    return sa.inspect(op.get_bind())


def _table_exists(table_name: str) -> bool:
    return table_name in _inspector().get_table_names()


def _column_exists(table_name: str, column_name: str) -> bool:
    if not _table_exists(table_name):
        return False
    return any(column['name'] == column_name for column in _inspector().get_columns(table_name))


def _index_exists(table_name: str, index_name: str) -> bool:
    if not _table_exists(table_name):
        return False
    return any(index['name'] == index_name for index in _inspector().get_indexes(table_name))


def _unique_exists(table_name: str, constraint_name: str) -> bool:
    if not _table_exists(table_name):
        return False
    return any(unique['name'] == constraint_name for unique in _inspector().get_unique_constraints(table_name))


def _drop_index_if_exists(table_name: str, index_name: str) -> None:
    if _index_exists(table_name, index_name):
        op.drop_index(index_name, table_name=table_name)


def _drop_unique_if_exists(table_name: str, constraint_name: str) -> None:
    if _unique_exists(table_name, constraint_name):
        op.drop_constraint(constraint_name, table_name=table_name, type_='unique')


def upgrade() -> None:
    if _table_exists('tag'):
        if not _column_exists('tag', 'tenant_id'):
            op.add_column('tag', sa.Column('tenant_id', sa.Integer, nullable=False, server_default='1'))
        if not _index_exists('tag', 'idx_tag_tenant_id'):
            op.create_index('idx_tag_tenant_id', 'tag', ['tenant_id'])
        if not _column_exists('tag', 'business_type'):
            op.add_column('tag', sa.Column('business_type', sa.String(length=32),
                                           nullable=False, server_default='application'))
        if not _column_exists('tag', 'business_id'):
            op.add_column('tag', sa.Column('business_id', sa.String(length=64),
                                           nullable=False, server_default=''))
        if not _column_exists('tag', 'scope'):
            op.add_column('tag', sa.Column('scope', sa.String(length=32),
                                           nullable=False, server_default='shared'))

        _drop_index_if_exists('tag', 'ix_tag_name')
        _drop_unique_if_exists('tag', 'uk_tag_name')
        if not _index_exists('tag', 'idx_tag_business'):
            op.create_index('idx_tag_business', 'tag', ['business_type', 'business_id', 'scope'])
        if not _index_exists('tag', 'uk_tag_business_scope_user_name'):
            op.create_index('uk_tag_business_scope_user_name', 'tag',
                            ['tenant_id', 'business_type', 'business_id', 'scope', 'user_id', 'name'],
                            unique=True)

    if _table_exists('taglink'):
        if not _column_exists('taglink', 'tenant_id'):
            op.add_column('taglink', sa.Column('tenant_id', sa.Integer, nullable=False, server_default='1'))
        if not _index_exists('taglink', 'idx_taglink_tenant_id'):
            op.create_index('idx_taglink_tenant_id', 'taglink', ['tenant_id'])
        _drop_unique_if_exists('taglink', 'resource_tag_uniq')
        if not _index_exists('taglink', 'resource_tag_uniq'):
            op.create_index('resource_tag_uniq', 'taglink',
                            ['tenant_id', 'resource_id', 'resource_type', 'tag_id'],
                            unique=True)
        if not _index_exists('taglink', 'idx_taglink_resource'):
            op.create_index('idx_taglink_resource', 'taglink',
                            ['resource_type', 'resource_id'])


def downgrade() -> None:
    if _table_exists('taglink'):
        _drop_index_if_exists('taglink', 'idx_taglink_resource')
        _drop_index_if_exists('taglink', 'resource_tag_uniq')
        if not _unique_exists('taglink', 'resource_tag_uniq'):
            op.create_unique_constraint('resource_tag_uniq', 'taglink',
                                        ['resource_id', 'resource_type', 'tag_id'])

    if _table_exists('tag'):
        _drop_index_if_exists('tag', 'uk_tag_business_scope_user_name')
        _drop_index_if_exists('tag', 'idx_tag_business')
        if not _index_exists('tag', 'ix_tag_name'):
            op.create_index('ix_tag_name', 'tag', ['name'], unique=True)
        if _column_exists('tag', 'scope'):
            op.drop_column('tag', 'scope')
        if _column_exists('tag', 'business_id'):
            op.drop_column('tag', 'business_id')
        if _column_exists('tag', 'business_type'):
            op.drop_column('tag', 'business_type')
