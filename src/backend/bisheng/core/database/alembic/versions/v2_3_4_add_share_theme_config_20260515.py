"""add share theme config table

Revision ID: add_share_theme_config_20260515
Revises: add_message_session_source_20260508
Create Date: 2026-05-15

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'add_share_theme_config_20260515'
down_revision: Union[str, Sequence[str], None] = 'add_message_session_source_20260508'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'share_theme_config',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('resource_type', sa.String(length=32), nullable=False, comment='Shared resource type'),
        sa.Column('resource_id', sa.String(length=64), nullable=False, comment='Shared resource ID'),
        sa.Column('theme_config', sa.JSON(), nullable=False, comment='Share page theme configuration'),
        sa.Column('created_by', sa.Integer(), nullable=True, comment='Created by user id'),
        sa.Column('updated_by', sa.Integer(), nullable=True, comment='Updated by user id'),
        sa.Column('create_time', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('update_time', sa.DateTime(), nullable=False,
                  server_default=sa.text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP')),
        sa.UniqueConstraint('resource_type', 'resource_id', name='uk_share_theme_resource'),
    )
    op.create_index('idx_share_theme_resource_type', 'share_theme_config', ['resource_type'])
    op.create_index('idx_share_theme_resource_id', 'share_theme_config', ['resource_id'])


def downgrade() -> None:
    op.drop_index('idx_share_theme_resource_id', table_name='share_theme_config')
    op.drop_index('idx_share_theme_resource_type', table_name='share_theme_config')
    op.drop_table('share_theme_config')
