"""Short-lived random browsing history, isolated by conversation and sender.

The tracker is used synchronously on AstrBot's event loop. Reservations are
visible before sending (which can await), and only successful sends become
recent history. No file contents, disk writes or network requests are needed.
"""
from __future__ import annotations

import random
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

Scope = tuple[str, str]


@dataclass
class _ScopeHistory:
    recent: OrderedDict[Path, float] = field(default_factory=OrderedDict)
    pending: Counter[Path] = field(default_factory=Counter)


@dataclass
class RandomViewReservation:
    paths: list[Path]
    scope: Scope | None = None
    state: _ScopeHistory | None = None


class RecentRandomViews:
    """Prefer unseen files, then least recently sent, with a bounded TTL cache."""

    def __init__(
        self, *, window_seconds: float = 300, scope_capacity: int = 512,
        history_capacity: int = 32768, clock=None,
    ):
        self.window_seconds = window_seconds
        self.scope_capacity = max(1, scope_capacity)
        self.history_capacity = max(1, history_capacity)
        self._clock = clock or time.monotonic
        self._entries: OrderedDict[Scope, _ScopeHistory] = OrderedDict()

    def _expire(self, state: _ScopeHistory, now: float) -> None:
        while state.recent:
            _, oldest = next(iter(state.recent.items()))
            if now - oldest < self.window_seconds:
                break
            state.recent.popitem(last=False)

    def reserve(
        self, scope: Scope | None, images: Iterable[Path], count: int,
    ) -> RandomViewReservation:
        # A file may appear more than once if the source collections overlap.
        candidates = list(dict.fromkeys(images))
        count = max(0, min(count, len(candidates)))
        if not count:
            return RandomViewReservation([])
        if scope is None:
            return RandomViewReservation(random.sample(candidates, count))

        state = self._entries.get(scope)
        if state is None:
            if len(self._entries) >= self.scope_capacity:
                # Never evict an in-flight reservation. In extreme saturation,
                # fall back to stateless sampling rather than blocking a reply.
                victim = next((key for key, item in self._entries.items()
                               if not item.pending), None)
                if victim is None:
                    return RandomViewReservation(random.sample(candidates, count))
                del self._entries[victim]
            state = self._entries[scope] = _ScopeHistory()
        self._entries.move_to_end(scope)
        self._expire(state, self._clock())

        fresh = [path for path in candidates
                 if path not in state.recent and path not in state.pending]
        picks = random.sample(fresh, min(count, len(fresh)))
        if len(picks) < count:
            # Non-pending files come first; ties among equally old files stay
            # random. Only reuse a pending file when the pool cannot fill a batch.
            old = [path for path in candidates
                   if path in state.recent or path in state.pending]
            random.shuffle(old)
            old.sort(key=lambda path: (
                path in state.pending, state.recent.get(path, float("-inf"))
            ))
            picks.extend(old[:count - len(picks)])
        state.pending.update(picks)
        return RandomViewReservation(picks, scope, state)

    def finish(self, reservation: RandomViewReservation, sent: Iterable[Path]) -> None:
        state = reservation.state
        if state is None:
            return
        # Release every reservation even when the transport failed. Concurrent
        # requests can reserve the same path when there are too few candidates.
        reservation.state = None
        successful = set(sent)
        now = self._clock()
        self._expire(state, now)
        for path in reservation.paths:
            state.pending[path] -= 1
            if state.pending[path] <= 0:
                del state.pending[path]
            if path in successful:
                state.recent[path] = now
                state.recent.move_to_end(path)
        if reservation.scope is not None:
            self._entries.move_to_end(reservation.scope)
        # Global history budget, evicting least recently used scopes/records
        # first. Pending reservations are independent and always retained.
        excess = sum(len(item.recent) for item in self._entries.values()) - self.history_capacity
        if excess > 0:
            for item in self._entries.values():
                while excess > 0 and item.recent:
                    item.recent.popitem(last=False)
                    excess -= 1
                if excess <= 0:
                    break
