"""add flow process id

Revision ID: add_flow_process_id_20260527
Revises: add_share_theme_config_20260515
Create Date: 2026-05-27

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'add_flow_process_id_20260527'
down_revision: Union[str, Sequence[str], None] = 'add_share_theme_config_20260515'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('flow', sa.Column('process_id', sa.String(length=128), nullable=True))
    op.create_unique_constraint('uk_flow_process_id', 'flow', ['process_id'])


def downgrade() -> None:
    op.drop_constraint('uk_flow_process_id', 'flow', type_='unique')
    op.drop_column('flow', 'process_id')
