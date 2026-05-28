"""rename flow process id to workflow code

Revision ID: rename_flow_process_id_20260528
Revises: add_flow_process_id_20260527
Create Date: 2026-05-28

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'rename_flow_process_id_20260528'
down_revision: Union[str, Sequence[str], None] = 'add_flow_process_id_20260527'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint('uk_flow_process_id', 'flow', type_='unique')
    op.alter_column(
        'flow',
        'process_id',
        new_column_name='workflow_code',
        existing_type=sa.String(length=128),
        existing_nullable=True,
    )
    op.create_unique_constraint('uk_flow_workflow_code', 'flow', ['workflow_code'])


def downgrade() -> None:
    op.drop_constraint('uk_flow_workflow_code', 'flow', type_='unique')
    op.alter_column(
        'flow',
        'workflow_code',
        new_column_name='process_id',
        existing_type=sa.String(length=128),
        existing_nullable=True,
    )
    op.create_unique_constraint('uk_flow_process_id', 'flow', ['process_id'])
