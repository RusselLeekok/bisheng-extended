"""add api key table

Revision ID: add_api_key_20260429
Revises: 9ba42685e830
Create Date: 2026-04-29

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'add_api_key_20260429'
down_revision: Union[str, Sequence[str], None] = '9ba42685e830'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'api_key',
        sa.Column('id', sa.String(length=36), nullable=False, comment='API Key ID'),
        sa.Column('name', sa.String(length=100), nullable=False, comment='API Key name'),
        sa.Column('api_key', sa.String(length=128), nullable=False, comment='Plain API Key'),
        sa.Column('status', sa.SmallInteger(), nullable=False, server_default='1',
                  comment='Status: 1=enabled, 2=disabled'),
        sa.Column('description', sa.String(length=500), nullable=True, comment='Description'),
        sa.Column('expire_time', sa.DateTime(), nullable=True, comment='Expiration time'),
        sa.Column('last_used_time', sa.DateTime(), nullable=True, comment='Last used time'),
        sa.Column('created_by', sa.Integer(), nullable=True, comment='Created by user id'),
        sa.Column('updated_by', sa.Integer(), nullable=True, comment='Updated by user id'),
        sa.Column('create_time', sa.DateTime(), nullable=False,
                  server_default=sa.text('CURRENT_TIMESTAMP'), comment='Create time'),
        sa.Column('update_time', sa.DateTime(), nullable=False,
                  server_default=sa.text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP'), comment='Update time'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('api_key', name='uk_api_key'),
        mysql_charset='utf8mb4',
        mysql_comment='API Key management table',
    )
    op.create_index('idx_api_key_status', 'api_key', ['status'])
    op.create_index('idx_api_key_created_by', 'api_key', ['created_by'])
    op.create_index('idx_api_key_create_time', 'api_key', ['create_time'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('idx_api_key_create_time', table_name='api_key')
    op.drop_index('idx_api_key_created_by', table_name='api_key')
    op.drop_index('idx_api_key_status', table_name='api_key')
    op.drop_table('api_key')
