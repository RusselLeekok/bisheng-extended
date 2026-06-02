"""Tenant context helpers for the single-tenant compatibility baseline."""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator


DEFAULT_TENANT_ID = 1
DEFAULT_TENANT_CODE = 'default'
DEFAULT_TENANT_NAME = 'Default Tenant'

_current_tenant_id: ContextVar[int] = ContextVar('current_tenant_id', default=DEFAULT_TENANT_ID)
_bypass_tenant_filter: ContextVar[bool] = ContextVar('bypass_tenant_filter', default=False)


def get_current_tenant_id() -> int:
    return _current_tenant_id.get()


def set_current_tenant_id(tenant_id: int):
    return _current_tenant_id.set(tenant_id or DEFAULT_TENANT_ID)


def reset_current_tenant_id(token) -> None:
    _current_tenant_id.reset(token)


def is_bypass_tenant_filter() -> bool:
    return _bypass_tenant_filter.get()


@contextmanager
def bypass_tenant_filter() -> Iterator[None]:
    token = _bypass_tenant_filter.set(True)
    try:
        yield
    finally:
        _bypass_tenant_filter.reset(token)
