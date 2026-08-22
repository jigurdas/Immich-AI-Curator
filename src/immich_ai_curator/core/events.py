from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TypeVar

EventType = TypeVar("EventType")


@dataclass(slots=True, kw_only=True)
class Event:
    event_type: str | None = field(default=None)


@dataclass(slots=True, kw_only=True)
class NewAssetDetected(Event):
    asset_id: str = field()


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[type[Event], list[Callable[[Event], Awaitable[None]]]] = {}

    def subscribe(self, event_type: type[Event], handler: Callable[[Event], Awaitable[None]]) -> None:
        self._subscribers.setdefault(event_type, []).append(handler)

    async def publish(self, event: Event) -> None:
        handlers = self._subscribers.get(type(event), [])
        for handler in handlers:
            await handler(event)
