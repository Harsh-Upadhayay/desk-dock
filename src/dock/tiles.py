"""The tile model and the background refresher that keeps every tile's latest value in memory."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Callable

log = logging.getLogger("dock")

OK, WARN, BAD, IDLE, UNKNOWN = "ok", "warn", "bad", "idle", "unknown"


class NotConfigured(Exception):
    """Raised by a collector whose settings are missing; the tile says what to set."""


@dataclass
class Tile:
    status: str = UNKNOWN
    value: str = "…"               # the big line
    detail: list = field(default_factory=list)   # up to ~4 short lines
    progress: float | None = None  # 0..1 for a bar, None for no bar
    link: str = ""                 # where "start working" goes


@dataclass
class Spec:
    id: str
    title: str
    group: str                      # "focus" tracks can be tapped to start a session
    every: int                      # seconds between refreshes
    collect: Callable[[], Tile]
    link: str = ""
    track: str = ""                 # session name: tapping starts a timed work session


class Board:
    def __init__(self, specs: list[Spec]):
        self.specs = specs
        self._lock = threading.Lock()
        self._tiles: dict[str, dict] = {
            s.id: {**asdict(Tile(link=s.link)), "updated": 0, "error": ""} for s in specs
        }

    def refresh(self, spec: Spec) -> None:
        try:
            tile = spec.collect()
            if not tile.link:
                tile.link = spec.link
            data = {**asdict(tile), "updated": time.time(), "error": ""}
        except NotConfigured as e:
            data = {**asdict(Tile(status=IDLE, value="not set up", detail=[str(e)], link=spec.link)),
                    "updated": time.time(), "error": ""}
        except Exception as e:  # one broken source must never take the page down
            log.warning("tile %s failed: %s", spec.id, e)
            with self._lock:
                prev = dict(self._tiles[spec.id])
            prev.update(status=UNKNOWN if not prev["updated"] else prev["status"],
                        error=f"{type(e).__name__}: {e}"[:160])
            data = prev
        with self._lock:
            self._tiles[spec.id] = data

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [{"id": s.id, "title": s.title, "group": s.group, "track": s.track, **self._tiles[s.id]}
                    for s in self.specs]

    def run_forever(self) -> None:
        due = {s.id: 0.0 for s in self.specs}
        while True:
            now = time.time()
            for s in self.specs:
                if now >= due[s.id]:
                    due[s.id] = now + s.every
                    threading.Thread(target=self.refresh, args=(s,), daemon=True, name=s.id).start()
            time.sleep(1)


def pct(x: float) -> str:
    return f"{round(x * 100)}%"


def ago(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 90:
        return f"{seconds}s ago"
    if seconds < 5400:
        return f"{seconds // 60}m ago"
    if seconds < 129600:
        return f"{seconds // 3600}h ago"
    return f"{seconds // 86400}d ago"


def until(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, m = divmod(seconds // 60, 60)
    if h >= 24:
        return f"{h // 24}d {h % 24}h"
    return f"{h}h {m:02d}m" if h else f"{m}m"
