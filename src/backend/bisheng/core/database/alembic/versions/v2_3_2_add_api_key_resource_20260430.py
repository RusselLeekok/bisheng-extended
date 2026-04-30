"""add api key resource auth

Revision ID: add_api_key_resource_20260430
Revises: add_api_key_20260429
Create Date: 2026-04-30

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'add_api_key_resource_20260430'
down_revision: Union[str, Sequence[str], None] = 'add_api_key_20260429'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'api_key_resource',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('api_key_id', sa.String(length=64), nullable=False),
        sa.Column('resource_type', sa.String(length=32), nullable=False),
        sa.Column('resource_id', sa.String(length=64), nullable=False),
        sa.Column('create_time', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.UniqueConstraint('api_key_id', 'resource_type', 'resource_id', name='uk_api_key_resource'),
    )
    op.create_index('idx_api_key_resource_key', 'api_key_resource', ['api_key_id'])
    op.create_index('idx_api_key_resource_resource', 'api_key_resource', ['resource_type', 'resource_id'])


def downgrade() -> None:
    op.drop_index('idx_api_key_resource_resource', table_name='api_key_resource')
    op.drop_index('idx_api_key_resource_key', table_name='api_key_resource')
    op.drop_table('api_key_resource')
