import threading
from typing import Dict

from bisheng.utils.util import get_cache_key


class GenerationStopped(Exception):
    """Raised when the user actively stops a streaming generation."""


class StopRegistry:

    def __init__(self) -> None:
        self._events: Dict[str, threading.Event] = {}
        self._lock = threading.Lock()

    def _get_event(self, flow_id: str, chat_id: str) -> threading.Event:
        key = get_cache_key(flow_id, chat_id)
        with self._lock:
            if key not in self._events:
                self._events[key] = threading.Event()
            return self._events[key]

    def clear(self, flow_id: str, chat_id: str) -> None:
        self._get_event(flow_id, chat_id).clear()

    def stop(self, flow_id: str, chat_id: str) -> None:
        self._get_event(flow_id, chat_id).set()

    def stopped(self, flow_id: str, chat_id: str) -> bool:
        return self._get_event(flow_id, chat_id).is_set()


stop_registry = StopRegistry()
