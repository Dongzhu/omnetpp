"""Deterministic discrete-event simulation kernel.

Events are ordered by ``(time, -priority, seq)`` so two events scheduled at the
same time fire in priority-descending, insertion order — a contract the quality
loop verifies for reproducibility.
"""
from __future__ import annotations

import heapq
import itertools
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

__all__ = ["Event", "Simulation"]


@dataclass(order=True)
class Event:
    time: float
    priority: float = field(compare=True)
    seq: int = field(compare=True)
    tag: str = field(compare=False, default="")
    payload: Any = field(compare=False, default=None)
    cancelled: bool = field(compare=False, default=False)

    # heapq pops the smallest tuple.  We want priority *descending*, so invert.
    def __lt__(self, other: "Event") -> bool:
        if self.time != other.time:
            return self.time < other.time
        if self.priority != other.priority:
            return self.priority > other.priority
        return self.seq < other.seq


class Simulation:
    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._heap: list[Event] = []
        self._seq = itertools.count()
        self.now: float = 0.0
        self.events_processed = 0
        self.processed: list[Event] = []
        self.processed_by_tag: dict[str, int] = {}

    def schedule(self, delay: float, handler: Callable, *, priority: float = 0.0,
                 tag: str = "", payload: Any = None) -> Event:
        return self.schedule_at(self.now + delay, handler, priority=priority, tag=tag,
                                payload=payload)

    def schedule_at(self, time: float, handler: Callable, *, priority: float = 0.0,
                    tag: str = "", payload: Any = None) -> Event:
        event = Event(time=time, priority=priority, seq=next(self._seq), tag=tag,
                      payload=payload)
        event._handler = handler  # type: ignore[attr-defined]
        heapq.heappush(self._heap, event)
        return event

    def cancel(self, event: Event) -> None:
        event.cancelled = True

    def run(self, until: Optional[float] = None, max_events: int = 100_000) -> None:
        guard = 0
        while self._heap and guard < max_events:
            guard += 1
            event = heapq.heappop(self._heap)
            if event.cancelled:
                continue
            if until is not None and event.time > until:
                heapq.heappush(self._heap, event)
                break
            self.now = event.time
            handler = getattr(event, "_handler", None)
            if handler is not None:
                handler(event)
            self.events_processed += 1
            self.processed.append(event)
            self.processed_by_tag[event.tag] = self.processed_by_tag.get(event.tag, 0) + 1
