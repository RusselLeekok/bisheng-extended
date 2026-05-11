"""add api call source fields to message session

Revision ID: add_message_session_source_20260508
Revises: add_api_key_resource_20260430
Create Date: 2026-05-08

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'add_message_session_source_20260508'
down_revision: Union[str, Sequence[str], None] = 'add_api_key_resource_20260430'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('message_session',
                  sa.Column('source', sa.String(length=32), nullable=False,
                            server_default='platform', comment='Session source: platform or api'))
    op.add_column('message_session',
                  sa.Column('api_key_id', sa.String(length=64), nullable=True,
                            comment='API Key ID for API calls'))
    op.create_index('idx_message_session_source', 'message_session', ['source'])
    op.create_index('idx_message_session_api_key_id', 'message_session', ['api_key_id'])


def downgrade() -> None:
    op.drop_index('idx_message_session_api_key_id', table_name='message_session')
    op.drop_index('idx_message_session_source', table_name='message_session')
    op.drop_column('message_session', 'api_key_id')
    op.drop_column('message_session', 'source')
