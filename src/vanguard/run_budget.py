"""Persistent whole-run time budget accounting."""

import time


class RunBudget:
    """A budget whose persisted remaining time can only decrease."""

    def __init__(self, expires_at, remaining_seconds, last_wall_time, monotonic,
                 blocker=None, *, wall_clock=None):
        self.expires_at = float(expires_at)
        self._remaining = max(0.0, float(remaining_seconds))
        self._last_wall = float(last_wall_time)
        self._monotonic = monotonic
        self._last_monotonic = float(monotonic())
        self._wall_clock = wall_clock
        self.blocker = blocker

    @classmethod
    def start(cls, seconds, *, wall_time=None, monotonic=None):
        if seconds < 0:
            raise ValueError("budget seconds must be non-negative")
        wall_clock = time.time if wall_time is None else None
        wall_time = wall_clock() if wall_clock is not None else wall_time
        monotonic = time.monotonic if monotonic is None else monotonic
        return cls(wall_time + seconds, seconds, wall_time, monotonic, wall_clock=wall_clock)

    @classmethod
    def resume(cls, state, *, wall_time=None, monotonic=None):
        wall_clock = time.time if wall_time is None else None
        wall_time = wall_clock() if wall_clock is not None else wall_time
        monotonic = time.monotonic if monotonic is None else monotonic
        expires = float(state["expires_at"])
        remaining = max(0.0, float(state["remaining_seconds"]))
        last_wall = float(state.get("last_wall_time", expires - remaining))
        backwards = wall_time < last_wall
        utc_remaining = max(0.0, expires - wall_time)
        return cls(expires, min(remaining, utc_remaining), max(wall_time, last_wall), monotonic,
                   "clock_moved_backwards" if backwards else None, wall_clock=wall_clock)

    def remaining(self):
        current = float(self._monotonic())
        elapsed = max(0.0, current - self._last_monotonic)
        wall = self._last_wall + elapsed if self._wall_clock is None else self._wall_clock()
        if wall < self._last_wall or current < self._last_monotonic:
            self.blocker = "clock_moved_backwards"
        self._last_wall = max(wall, self._last_wall)
        self._last_monotonic = max(current, self._last_monotonic)
        self._remaining = max(0.0, min(self._remaining - elapsed, self.expires_at - self._last_wall))
        return self._remaining

    def snapshot(self):
        return {"expires_at": self.expires_at, "remaining_seconds": self.remaining(),
                "last_wall_time": self._last_wall}

    def available_after(self, reserve):
        if reserve < 0:
            raise ValueError("Reserve must be non-negative")
        return max(0.0, self.remaining() - reserve) if not self.blocker else 0.0
