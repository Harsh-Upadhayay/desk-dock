"""Tiles the dock measures itself: internet health, the face camera, the clock and calendar,
and the ones that read its own database (focus time, system design)."""
from __future__ import annotations

import socket
import statistics
import time
import urllib.parse
from datetime import date, datetime, timedelta

from ..config import Config
from ..http import fetch
from ..store import Store
from ..tiles import BAD, IDLE, OK, WARN, NotConfigured, Tile, until

TRACKS = {  # session track -> label shown in Focus
    "japanese": "Japanese", "leetcode": "LeetCode", "sysdesign": "System design", "jobhunt": "Job hunt",
    "homelab": "Homelab", "pipeline": "Pipeline",
}


def _tcp_ms(host: str, port: int, timeout: float = 2) -> float | None:
    t = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return (time.perf_counter() - t) * 1000
    except OSError:
        return None


class Internet:
    """Latency and loss every refresh; a 10 MB download test at most every 6 hours."""
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.speed: tuple[float, float] | None = None   # (Mbit/s, when)

    def __call__(self) -> Tile:
        samples = [_tcp_ms(h, p) for h, p in (("1.1.1.1", 443), ("8.8.8.8", 443), ("1.0.0.1", 443),
                                              ("8.8.4.4", 443), ("1.1.1.1", 53), ("8.8.8.8", 53))]
        ok = [s for s in samples if s is not None]
        loss = 1 - len(ok) / len(samples)
        if not ok:
            return Tile(status=BAD, value="offline", detail=["no route to 1.1.1.1 / 8.8.8.8"])
        if not self.speed or time.time() - self.speed[1] > 6 * 3600:
            try:
                t = time.perf_counter()
                n = len(fetch("https://speed.cloudflare.com/__down?bytes=10000000", timeout=60))
                self.speed = (n * 8 / (time.perf_counter() - t) / 1e6, time.time())
            except Exception:
                pass
        med = statistics.median(ok)
        detail = [f"median {med:.0f} ms · max {max(ok):.0f} · loss {loss:.0%}"]
        if self.speed:
            detail.append(f"down ~{self.speed[0]:.0f} Mbit/s · {until(time.time() - self.speed[1])} ago")
        status = BAD if loss > .3 else WARN if loss or med > 80 else OK
        return Tile(status=status, value=f"{med:.0f} ms", detail=detail)


def facecam(cfg: Config) -> Tile:
    """Asks the tablet's RTSP server to describe its stream, which proves the camera app is up."""
    if not cfg.facecam_rtsp:
        raise NotConfigured("FACECAM_RTSP")
    u = urllib.parse.urlparse(cfg.facecam_rtsp)
    t = time.perf_counter()
    try:
        with socket.create_connection((u.hostname, u.port or 554), timeout=3) as s:
            s.sendall(f"DESCRIBE {cfg.facecam_rtsp} RTSP/1.0\r\nCSeq: 1\r\nAccept: application/sdp\r\n\r\n".encode())
            s.settimeout(3)
            reply = s.recv(4096).decode("latin-1", "replace")
    except OSError as e:
        return Tile(status=BAD, value="offline", detail=[f"{u.hostname}: {e.strerror or e}"])
    ms = (time.perf_counter() - t) * 1000
    first = reply.split("\r\n", 1)[0]
    fps = next((ln.split(":", 1)[1] for ln in reply.splitlines() if ln.startswith("a=framerate:")), "")
    size = next((ln.split(":", 1)[1].split(" ", 1)[-1] for ln in reply.splitlines()
                 if ln.startswith("a=x-dimensions:") or ln.startswith("a=cliprect:")), "")
    if " 200 " not in first + " ":
        return Tile(status=WARN, value="answering, no stream", detail=[first[:60]])
    detail = [f"stream ready · {ms:.0f} ms"]
    if fps or size:
        detail.append(" · ".join(x for x in (f"{fps.strip()} fps" if fps else "", size.strip()) if x))
    return Tile(status=OK, value="live", detail=detail)


class Calendar:
    """Clock plus the next event from a private iCal link (Google Calendar: Settings, your
    calendar, "Secret address in iCal format"). Only simple, non-recurring events are read."""
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.events: list[tuple[datetime, str]] = []
        self.loaded = 0.0

    def _load(self) -> None:
        text = fetch(self.cfg.calendar_ics_url, timeout=20).decode("utf-8", "replace").replace("\r\n ", "")
        events, cur = [], {}
        for line in text.splitlines():
            if line == "BEGIN:VEVENT":
                cur = {}
            elif line == "END:VEVENT":
                if "DTSTART" in cur and "SUMMARY" in cur:
                    events.append((cur["DTSTART"], cur["SUMMARY"]))
            elif ":" in line:
                k, v = line.split(":", 1)
                name = k.split(";", 1)[0]
                if name == "DTSTART":
                    cur["DTSTART"] = _ics_time(k, v, self.cfg.tz)
                elif name == "SUMMARY":
                    cur["SUMMARY"] = v.replace("\\,", ",")
        self.events = sorted(e for e in events if e[0] is not None)
        self.loaded = time.time()

    def __call__(self) -> Tile:
        now = datetime.now(self.cfg.tz)
        detail = [now.strftime("%A, %d %B")]
        if self.cfg.calendar_ics_url:
            if time.time() - self.loaded > 900:
                self._load()
            upcoming = [(t, s) for t, s in self.events if t >= now - timedelta(minutes=10)][:3]
            for t, s in upcoming:
                when = t.strftime("%H:%M") if t.date() == now.date() else t.strftime("%a %H:%M")
                detail.append(f"{when}  {s[:40]}")
            if not upcoming:
                detail.append("nothing on the calendar")
        return Tile(status=OK, value=now.strftime("%H:%M"), detail=detail,
                    link="https://calendar.google.com/calendar/r/day")


def _ics_time(key: str, v: str, tz) -> datetime | None:
    try:
        if "VALUE=DATE" in key:
            return datetime.strptime(v, "%Y%m%d").replace(tzinfo=tz)
        if v.endswith("Z"):
            from datetime import timezone
            return datetime.strptime(v, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone(tz)
        from zoneinfo import ZoneInfo
        zone = ZoneInfo(key.split("TZID=", 1)[1].split(";")[0]) if "TZID=" in key else tz
        return datetime.strptime(v, "%Y%m%dT%H%M%S").replace(tzinfo=zone)
    except (ValueError, KeyError):
        return None


def focus(cfg: Config, store: Store) -> Tile:
    now = datetime.now(cfg.tz)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    by = store.seconds_by_track(midnight)
    week = store.seconds_by_track(midnight - 6 * 86400)
    active = store.active_session()
    total = sum(by.values())
    detail = []
    if active:
        detail.append(f"now: {TRACKS.get(active['track'], active['track'])} · "
                      f"{until(time.time() - active['started'])}")
    detail += [f"{TRACKS.get(k, k)} {until(v)}" for k, v in sorted(by.items(), key=lambda kv: -kv[1])][:3]
    detail.append(f"this week {until(sum(week.values()))}")
    return Tile(status=OK if total else IDLE, value=until(total) if total else "0m today", detail=detail)


def streak(days: set, today: date) -> int:
    n, d = 0, today
    if d not in days:
        d -= timedelta(days=1)
    while d in days:
        n, d = n + 1, d - timedelta(days=1)
    return n


def sysdesign(cfg: Config, store: Store) -> Tile:
    topics = store.sysdesign()
    done = [t for t in topics if t["done"]]
    nxt = next((t for t in topics if not t["done"]), None)
    week = sum(1 for t in done if t["done"] > time.time() - 7 * 86400)
    s = streak(store.active_days("sysdesign", cfg.tz), datetime.now(cfg.tz).date())
    detail = [f"{len(done)}/{len(topics)} topics · {week} this week"]
    for section in ("Foundations", "Problems"):
        part = [t for t in topics if t["section"] == section]
        detail.append(f"{section.lower()} {sum(1 for t in part if t['done'])}/{len(part)}")
    if nxt:
        detail.append(f"next: {nxt['title'][:44]}")
    if s:
        detail.append(f"session streak {s} days")
    return Tile(status=OK if week else WARN, value=f"{round(100 * len(done) / len(topics))}% covered",
                detail=detail, progress=len(done) / len(topics), link=cfg.links.get("sysdesign", ""))
