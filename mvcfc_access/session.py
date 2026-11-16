"""Shared mode names and freshness checks for live combat state."""
from __future__ import annotations

LOCAL_MODES = {"Arcade", "Training", "Versus"}


class Freshness:
    def __init__(self) -> None:
        self.signature = None
        self.changed: float | None = None

    def observe(self, signature, now: float) -> bool:
        if signature is None:
            self.signature = None
            self.changed = None
            return False
        if self.signature is not None and signature != self.signature:
            self.changed = now
        self.signature = signature
        return self.changed is not None and now - self.changed <= 0.32
