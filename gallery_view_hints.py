"""Bounded, process-local tracking for contextual single-image browsing tips."""
from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class _BrowseState:
    category: str = ""
    visits: list[tuple[float, str | None]] = field(default_factory=list)
    cooldown_until: float = 0.0


class ViewHintTracker:
    """Track successful single-category views separately per conversation and sender."""

    window_seconds = 30
    cooldown_seconds = 30 * 60
    threshold = 3

    def __init__(self, *, capacity: int = 4096, clock=None):
        self.capacity = capacity
        self._clock = clock or time.monotonic
        self._entries: dict[tuple[str, str], _BrowseState] = {}

    def record(self, scope: tuple[str, str], category: str, message_id: str | None = None) -> bool:
        """Return True once on the third distinct view within the rolling window."""
        now = self._clock()
        state = self._entries.get(scope)
        if state is None:
            if len(self._entries) >= self.capacity:
                # Keep active cooldowns intact; skip a new scope if every slot is live.
                expired = [
                    key for key, item in self._entries.items()
                    if item.cooldown_until <= now
                    and (not item.visits or now - item.visits[-1][0] > self.window_seconds)
                ]
                for key in expired:
                    del self._entries[key]
                if len(self._entries) >= self.capacity:
                    return False
            state = self._entries[scope] = _BrowseState()
        if now < state.cooldown_until:
            return False
        if state.category != category:
            state.category = category
            state.visits.clear()
        state.visits = [
            (ts, mid) for ts, mid in state.visits if now - ts <= self.window_seconds
        ]
        # A single QQ message may reach two registered handlers; it is one request.
        if message_id is not None and any(mid == message_id for _, mid in state.visits):
            return False
        state.visits.append((now, message_id))
        if len(state.visits) < self.threshold:
            return False
        state.visits.clear()
        state.cooldown_until = now + self.cooldown_seconds
        return True

    def reset(self, scope: tuple[str, str]) -> None:
        """Forget a streak after an explicit multi-view, without bypassing cooldown."""
        state = self._entries.get(scope)
        if state is None:
            return
        if self._clock() >= state.cooldown_until:
            self._entries.pop(scope, None)
        else:
            state.category = ""
            state.visits.clear()
