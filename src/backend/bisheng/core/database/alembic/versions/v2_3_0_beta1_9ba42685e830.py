"""Add a metadata_fields field to the knowledge table.

Revision ID: 9ba42685e830
Revises: 
Create Date: 2025-11-11 16:00:42.582363

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '9ba42685e830'
down_revision: Union[str, Sequence[str], None] = None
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


def upgrade() -> None:
    """Upgrade schema."""
    if not _column_exists('knowledge', 'metadata_fields'):
        op.add_column('knowledge', sa.Column('metadata_fields', sa.JSON, nullable=True, comment='Metadata Field Configuration for Knowledge Base'))

    # knowledgefile OF TABLE)extra_meta to user_metadata Data field
    if not _column_exists('knowledgefile', 'user_metadata'):
        op.add_column('knowledgefile', sa.Column('user_metadata', sa.JSON, nullable=True, comment='User-defined metadata'))

    # Taking the original extra_meta Data migration of fields to user_metadata Data field
    if _column_exists('knowledgefile', 'extra_meta'):
        op.execute('UPDATE knowledgefile SET user_metadata = extra_meta WHERE user_metadata IS NULL')

        op.drop_column('knowledgefile', 'extra_meta')

    if not _column_exists('knowledgefile', 'updater_id'):
        op.add_column('knowledgefile', sa.Column('updater_id', sa.INT, nullable=True, comment='Updated ByID'))


def downgrade() -> None:
    """Downgrade schema."""
    if _column_exists('knowledge', 'metadata_fields'):
        op.drop_column('knowledge', 'metadata_fields')

    # Recovery knowledgefile OF TABLE) extra_meta Data field
    if not _column_exists('knowledgefile', 'extra_meta'):
        op.add_column('knowledgefile',
                      sa.Column('extra_meta', sa.VARCHAR(255), nullable=True, comment='User-defined metadata'))
    if _column_exists('knowledgefile', 'user_metadata'):
        op.execute('UPDATE knowledgefile SET extra_meta = user_metadata WHERE extra_meta IS NULL')
        op.drop_column('knowledgefile', 'user_metadata')

    if _column_exists('knowledgefile', 'updater_id'):
        op.drop_column('knowledgefile', 'updater_id')
