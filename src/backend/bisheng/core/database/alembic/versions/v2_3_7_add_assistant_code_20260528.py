"""add assistant assistant_code

Revision ID: v2_3_7_add_assistant_code_20260528
Revises: v2_3_6_rename_flow_process_id_to_workflow_code_20260528
Create Date: 2026-05-28
"""

from alembic import op
import sqlalchemy as sa


revision = 'v2_3_7_add_assistant_code_20260528'
down_revision = 'rename_flow_process_id_20260528'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('assistant', sa.Column('assistant_code', sa.String(length=128), nullable=True))
    op.create_unique_constraint('uk_assistant_assistant_code', 'assistant', ['assistant_code'])


def downgrade():
    op.drop_constraint('uk_assistant_assistant_code', 'assistant', type_='unique')
    op.drop_column('assistant', 'assistant_code')
