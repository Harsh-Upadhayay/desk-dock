"""SQLite state: work sessions, the system design checklist and the job hunt ledger."""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY, track TEXT NOT NULL, started REAL NOT NULL, ended REAL
);
CREATE TABLE IF NOT EXISTS sysdesign (
  id TEXT PRIMARY KEY, section TEXT NOT NULL, title TEXT NOT NULL, ord INTEGER NOT NULL,
  done REAL
);
CREATE TABLE IF NOT EXISTS jobs (
  company TEXT PRIMARY KEY, stage TEXT NOT NULL, subject TEXT, last_mail REAL NOT NULL,
  first_mail REAL NOT NULL
);
"""

# Core concepts first, then the classic interview problems. Ticked off on /sysdesign.
SYSDESIGN_TOPICS = [
    ("Foundations", [
        "Delivery framework: requirements, entities, API, high-level, deep dives",
        "Back-of-envelope estimation", "Networking: TCP, HTTP, WebSockets, gRPC",
        "API design: REST, pagination, idempotency", "Data modeling and choosing a database",
        "Caching: patterns, eviction, invalidation", "Sharding and partitioning",
        "Replication and consistency (CAP, PACELC)", "Consistent hashing",
        "Message queues and streams (Kafka)", "Indexing: B-tree, LSM, inverted, geo",
        "Rate limiting algorithms", "Distributed locks and leader election",
        "Search and full-text indexing", "Blob storage and CDNs",
        "Observability: metrics, logs, tracing", "Agentic and LLM system design",
    ]),
    ("Problems", [
        "URL shortener", "Rate limiter", "News feed", "Chat (WhatsApp)", "Dropbox / file sync",
        "YouTube / video streaming", "Ticketmaster", "Uber / ride matching", "Web crawler",
        "Top-K / leaderboard", "Notification system", "Ad click aggregator",
        "Distributed job scheduler", "Payment system", "Google Docs / collaborative editing",
        "Search autocomplete", "Metrics monitoring system",
    ]),
]


class Store:
    def __init__(self, path: str):
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._db.executescript(SCHEMA)
        with self.tx() as db:
            n = 0
            for section, titles in SYSDESIGN_TOPICS:
                for title in titles:
                    n += 1
                    db.execute("INSERT OR IGNORE INTO sysdesign(id, section, title, ord) VALUES (?,?,?,?)",
                               (_slug(title), section, title, n))

    @contextmanager
    def tx(self):
        with self._lock:
            self._db.execute("BEGIN")
            try:
                yield self._db
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

    def q(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    # --- sessions -------------------------------------------------------------------------
    def active_session(self):
        rows = self.q("SELECT * FROM sessions WHERE ended IS NULL ORDER BY started DESC LIMIT 1")
        return dict(rows[0]) if rows else None

    def start_session(self, track: str) -> dict:
        now = time.time()
        with self.tx() as db:
            db.execute("UPDATE sessions SET ended=? WHERE ended IS NULL", (now,))
            db.execute("INSERT INTO sessions(track, started) VALUES (?,?)", (track, now))
        return self.active_session()

    def stop_session(self) -> None:
        with self.tx() as db:
            db.execute("UPDATE sessions SET ended=? WHERE ended IS NULL", (time.time(),))

    def seconds_by_track(self, since: float) -> dict[str, float]:
        now = time.time()
        out: dict[str, float] = {}
        for r in self.q("SELECT track, started, ended FROM sessions WHERE COALESCE(ended, ?) > ?", (now, since)):
            out[r["track"]] = out.get(r["track"], 0) + (r["ended"] or now) - max(r["started"], since)
        return out

    def active_days(self, track: str, tz, days: int = 60) -> set:
        from datetime import datetime
        rows = self.q("SELECT started FROM sessions WHERE track=? AND started > ?",
                      (track, time.time() - days * 86400))
        return {datetime.fromtimestamp(r["started"], tz).date() for r in rows}

    # --- system design --------------------------------------------------------------------
    def sysdesign(self) -> list[dict]:
        return [dict(r) for r in self.q("SELECT * FROM sysdesign ORDER BY ord")]

    def toggle_sysdesign(self, topic_id: str) -> None:
        with self.tx() as db:
            db.execute("UPDATE sysdesign SET done = CASE WHEN done IS NULL THEN ? ELSE NULL END WHERE id=?",
                       (time.time(), topic_id))

    # --- job hunt -------------------------------------------------------------------------
    def upsert_job(self, company: str, stage: str, subject: str, when: float, rank: dict) -> None:
        """Keep the furthest stage seen for a company (an offer is never downgraded by a later
        newsletter), but a rejection after an interview still ends it."""
        with self.tx() as db:
            row = db.execute("SELECT * FROM jobs WHERE company=?", (company,)).fetchone()
            if row is None:
                db.execute("INSERT INTO jobs VALUES (?,?,?,?,?)", (company, stage, subject, when, when))
                return
            first = min(row["first_mail"], when)
            if when >= row["last_mail"] and (rank[stage] >= rank[row["stage"]] or stage == "rejected"):
                db.execute("UPDATE jobs SET stage=?, subject=?, last_mail=?, first_mail=? WHERE company=?",
                           (stage, subject, when, first, company))
            else:
                db.execute("UPDATE jobs SET first_mail=? WHERE company=?", (first, company))

    def jobs(self) -> list[dict]:
        return [dict(r) for r in self.q("SELECT * FROM jobs ORDER BY last_mail DESC")]


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in s.lower()).strip("-")[:60]
