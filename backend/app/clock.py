"""Injectable time source (spec 6.7, 12: every confirmation decision uses Asia/Seoul).

Endpoints get the clock through the ``get_clock`` dependency, so tests replace it with a
``FixedClock`` via ``app.dependency_overrides[get_clock]``.
"""

from datetime import datetime
from typing import Protocol

from app.domain.months import KST


class Clock(Protocol):
    def now(self) -> datetime:
        """Current time as a timezone-aware datetime."""
        ...


class SystemClock:
    """Real time in KST (Asia/Seoul has a fixed +09:00 offset, no DST)."""

    def now(self) -> datetime:
        return datetime.now(KST)


class FixedClock:
    """Clock frozen at a given aware datetime; ``set`` moves it (tests)."""

    def __init__(self, at: datetime) -> None:
        self._at = at
        self.set(at)

    def set(self, at: datetime) -> None:
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("FixedClock requires a timezone-aware datetime")
        self._at = at

    def now(self) -> datetime:
        return self._at


_SYSTEM_CLOCK = SystemClock()


def get_clock() -> Clock:
    """FastAPI dependency returning the application clock."""
    return _SYSTEM_CLOCK
