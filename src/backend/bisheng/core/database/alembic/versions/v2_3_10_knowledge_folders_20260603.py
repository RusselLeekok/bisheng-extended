"""add knowledge folders

Revision ID: v2_3_10_knowledge_folders_20260603
Revises: v2_3_9_knowledge_file_tags_20260601
Create Date: 2026-06-03
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'v2_3_10_knowledge_folders_20260603'
down_revision: Union[str, Sequence[str], None] = 'v2_3_9_knowledge_file_tags_20260601'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _inspector():
    return sa.inspect(op.get_bind())


def _table_exists(table_name: str) -> bool:
    return table_name in _inspector().get_table_names()


def _index_exists(table_name: str, index_name: str) -> bool:
    if not _table_exists(table_name):
        return False
    return any(index['name'] == index_name for index in _inspector().get_indexes(table_name))


def upgrade() -> None:
    if not _table_exists('knowledgefolder'):
        op.create_table(
            'knowledgefolder',
            sa.Column('knowledge_id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=200), nullable=False),
            sa.Column('full_path', sa.String(length=512), nullable=False),
            sa.Column('parent_path', sa.String(length=512), nullable=False, server_default=''),
            sa.Column('level', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('user_id', sa.Integer(), nullable=True),
            sa.Column('user_name', sa.String(length=255), nullable=True),
            sa.Column('create_time', sa.DateTime(), nullable=False,
                      server_default=sa.text('CURRENT_TIMESTAMP')),
            sa.Column('update_time', sa.DateTime(), nullable=False,
                      server_default=sa.text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP')),
            sa.Column('id', sa.Integer(), nullable=False, autoincrement=True),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('knowledge_id', 'full_path', name='uk_knowledge_folder_path'),
        )
    if not _index_exists('knowledgefolder', 'idx_knowledgefolder_parent'):
        op.create_index('idx_knowledgefolder_parent', 'knowledgefolder',
                        ['knowledge_id', 'parent_path'])
    if not _index_exists('knowledgefolder', 'idx_knowledgefolder_path'):
        op.create_index('idx_knowledgefolder_path', 'knowledgefolder',
                        ['knowledge_id', 'full_path'])


def downgrade() -> None:
    if _table_exists('knowledgefolder'):
        if _index_exists('knowledgefolder', 'idx_knowledgefolder_path'):
            op.drop_index('idx_knowledgefolder_path', table_name='knowledgefolder')
        if _index_exists('knowledgefolder', 'idx_knowledgefolder_parent'):
            op.drop_index('idx_knowledgefolder_parent', table_name='knowledgefolder')
        op.drop_table('knowledgefolder')
