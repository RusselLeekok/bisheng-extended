"""add default tenant compatibility baseline

Revision ID: v2_3_8_default_tenant_20260601
Revises: v2_3_7_add_assistant_code_20260528
Create Date: 2026-06-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'v2_3_8_default_tenant_20260601'
down_revision: Union[str, Sequence[str], None] = 'v2_3_7_add_assistant_code_20260528'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TENANT_TABLES = [
    'flow',
    'flowversion',
    'assistant',
    'assistantlink',
    'tag',
    'taglink',
    'chatmessage',
    'message_session',
    't_report',
    't_variable_value',
    'template',
    'group',
    'groupresource',
    'role',
    'roleaccess',
    'usergroup',
    'evaluation',
    'dataset',
    'auditlog',
    'marktask',
    'markrecord',
    'markappuser',
    'invitecode',
    'knowledge',
    'knowledgefile',
    'qaknowledge',
    't_gpts_tools',
    't_gpts_tools_type',
    'share_link',
    'finetune',
    'presettrain',
    'modeldeploy',
    'server',
    'sftmodel',
    'llm_server',
    'llm_model',
    'api_key',
    'api_key_resource',
    'share_theme_config',
]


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


def upgrade() -> None:
    if not _table_exists('tenant'):
        op.create_table(
            'tenant',
            sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
            sa.Column('tenant_code', sa.String(length=64), nullable=False),
            sa.Column('tenant_name', sa.String(length=128), nullable=False),
            sa.Column('status', sa.String(length=16), nullable=False, server_default='active'),
            sa.Column('create_time', sa.DateTime, nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
            sa.Column('update_time', sa.DateTime, nullable=False,
                      server_default=sa.text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP')),
            sa.UniqueConstraint('tenant_code', name='uk_tenant_code'),
        )
    if not _index_exists('tenant', 'idx_tenant_status'):
        op.create_index('idx_tenant_status', 'tenant', ['status'])

    if not _table_exists('user_tenant'):
        op.create_table(
            'user_tenant',
            sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
            sa.Column('user_id', sa.Integer, nullable=False),
            sa.Column('tenant_id', sa.Integer, nullable=False, server_default='1'),
            sa.Column('is_default', sa.Integer, nullable=False, server_default='1'),
            sa.Column('status', sa.String(length=16), nullable=False, server_default='active'),
            sa.Column('last_access_time', sa.DateTime, nullable=True),
            sa.Column('join_time', sa.DateTime, nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
            sa.UniqueConstraint('user_id', 'tenant_id', name='uk_user_tenant'),
        )
    if not _index_exists('user_tenant', 'idx_user_tenant_user_id'):
        op.create_index('idx_user_tenant_user_id', 'user_tenant', ['user_id'])
    if not _index_exists('user_tenant', 'idx_user_tenant_tenant_id'):
        op.create_index('idx_user_tenant_tenant_id', 'user_tenant', ['tenant_id'])

    for table_name in TENANT_TABLES:
        if not _table_exists(table_name):
            continue
        if not _column_exists(table_name, 'tenant_id'):
            op.add_column(table_name, sa.Column('tenant_id', sa.Integer, nullable=False, server_default='1'))
        index_name = f'idx_{table_name}_tenant_id'
        if not _index_exists(table_name, index_name):
            op.create_index(index_name, table_name, ['tenant_id'])

    op.execute(
        "INSERT IGNORE INTO tenant (id, tenant_code, tenant_name, status) "
        "VALUES (1, 'default', 'Default Tenant', 'active')"
    )
    if _table_exists('user'):
        op.execute(
            "INSERT INTO user_tenant (user_id, tenant_id, is_default, status) "
            "SELECT u.user_id, 1, 1, 'active' FROM user u "
            "WHERE NOT EXISTS ("
            "  SELECT 1 FROM user_tenant ut "
            "  WHERE ut.user_id = u.user_id AND ut.tenant_id = 1"
            ")"
        )


def downgrade() -> None:
    for table_name in reversed(TENANT_TABLES):
        index_name = f'idx_{table_name}_tenant_id'
        if _index_exists(table_name, index_name):
            op.drop_index(index_name, table_name=table_name)
        if _column_exists(table_name, 'tenant_id'):
            op.drop_column(table_name, 'tenant_id')

    if _table_exists('user_tenant'):
        op.drop_table('user_tenant')
    if _table_exists('tenant'):
        op.drop_table('tenant')
