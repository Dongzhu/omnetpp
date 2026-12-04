"""A small deterministic discrete-event simulation kernel.

Inspired by OMNeT++'s event scheduler: events are ordered by (time, priority,
insertion sequence).  The insertion sequence makes runs fully reproducible for
a given seed, which is essential for simulation experiments and regression
tests.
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
    priority: int
    seq: int
    fn: Callable[[], Any] = field(compare=False)
    tag: str = field(compare=False, default="")
    cancelled: bool = field(compare=False, default=False)


class Simulation:
    def __init__(self, max_events: int = 2_000_000):
        self._heap: list[Event] = []
        self._seq = itertools.count()
        self.now: float = 0.0
        self.max_events = max_events
        self.processed = 0
        self.processed_by_tag: dict[str, int] = {}

    def schedule(self, delay: float, fn: Callable[[], Any], priority: int = 0, tag: str = "") -> Event:
        delay = max(0.0, float(delay))
        event = Event(self.now + delay, -int(priority), next(self._seq), fn, tag)
        heapq.heappush(self._heap, event)
        return event

    def schedule_at(self, when: float, fn: Callable[[], Any], priority: int = 0, tag: str = "") -> Event:
        return self.schedule(max(0.0, float(when) - self.now), fn, priority, tag)

    def cancel(self, event: Event) -> None:
        event.cancelled = True

    @property
    def pending(self) -> int:
        return len(self._heap)

    def run(self, until: Optional[float] = None, max_steps: Optional[int] = None) -> int:
        """Run events until ``until`` (inclusive) or the queue drains."""
        steps = 0
        while self._heap:
            top = self._heap[0]
            if until is not None and top.time > until + 1e-9:
                break
            if max_steps is not None and steps >= max_steps:
                break
            event = heapq.heappop(self._heap)
            if event.cancelled:
                continue
            self.now = event.time
            self.processed += 1
            self.processed_by_tag[event.tag] = self.processed_by_tag.get(event.tag, 0) + 1
            steps += 1
            if self.processed > self.max_events:
                raise RuntimeError("simulation event budget exceeded")
            event.fn()
        if until is not None and self.now < until:
            self.now = until
        return steps

    def reset(self) -> None:
        self._heap.clear()
        self._seq = itertools.count()
        self.now = 0.0
        self.processed = 0
        self.processed_by_tag.clear()
