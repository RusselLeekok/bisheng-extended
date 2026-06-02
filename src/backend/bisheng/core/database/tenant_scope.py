"""SQLAlchemy tenant scope hooks for default-tenant compatibility."""

import logging
from typing import List, Type

from sqlalchemy import event
from sqlalchemy.orm import Session, with_loader_criteria
from sqlmodel import SQLModel

from bisheng.core.context.tenant import get_current_tenant_id, is_bypass_tenant_filter


logger = logging.getLogger(__name__)

TENANT_BYPASS_EXECUTION_OPTION = 'tenant_bypass'

_TENANT_EVENTS_REGISTERED = False


def _get_tenant_scoped_classes() -> List[Type]:
    registry = getattr(SQLModel, 'registry', None) or getattr(SQLModel, '_sa_registry', None)
    if not registry:
        return []

    tenant_classes = []
    for mapper in list(registry.mappers):
        model_cls = mapper.class_
        if getattr(model_cls, '__table__', None) is None:
            continue
        if hasattr(model_cls, 'tenant_id'):
            tenant_classes.append(model_cls)
    return tenant_classes


def _tenant_criteria(tenant_id: int):
    return lambda model_cls: model_cls.tenant_id == tenant_id


def configure_tenant_scope_events() -> None:
    global _TENANT_EVENTS_REGISTERED
    if _TENANT_EVENTS_REGISTERED:
        return

    @event.listens_for(Session, 'do_orm_execute')
    def _add_tenant_criteria(execute_state):
        if is_bypass_tenant_filter():
            return
        if execute_state.execution_options.get(TENANT_BYPASS_EXECUTION_OPTION):
            return
        if execute_state.is_column_load or execute_state.is_relationship_load:
            return
        if not (execute_state.is_select or execute_state.is_update or execute_state.is_delete):
            return

        tenant_id = get_current_tenant_id()
        tenant_classes = _get_tenant_scoped_classes()
        if not tenant_classes:
            return

        try:
            execute_state.statement = execute_state.statement.options(*[
                with_loader_criteria(model_cls, _tenant_criteria(tenant_id), include_aliases=True)
                for model_cls in tenant_classes
            ])
        except Exception as exc:
            logger.debug('Skipped tenant criteria for statement: %s', exc)

    @event.listens_for(Session, 'before_flush')
    def _set_new_object_tenant(session, flush_context, instances):
        if is_bypass_tenant_filter():
            return

        tenant_id = get_current_tenant_id()
        for obj in session.new:
            if hasattr(obj, 'tenant_id'):
                setattr(obj, 'tenant_id', tenant_id)

    _TENANT_EVENTS_REGISTERED = True
