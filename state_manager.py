"""SQLite-backed state for runs, alerts (with dedup), and seen headlines."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from config import DB_PATH, DEDUP_REARM_DAYS

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  timestamp TEXT NOT NULL,
  data_snapshot TEXT NOT NULL,
  llm_response TEXT NOT NULL,
  alert_sent INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  timestamp TEXT NOT NULL,
  signal_category TEXT NOT NULL,
  severity TEXT NOT NULL,
  evidence_hash TEXT NOT NULL,
  acknowledged INTEGER DEFAULT 0,
  rearm_at TEXT
);

CREATE TABLE IF NOT EXISTS seen_headlines (
  url TEXT PRIMARY KEY,
  first_seen TEXT NOT NULL
);
"""

SEVERITY_RANK = {"monitoring": 1, "important": 2, "critical": 3}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _evidence_hash(evidence: Any) -> str:
    payload = json.dumps(evidence, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@contextmanager
def _connect(db_path: Path = DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with _connect(db_path) as conn:
        conn.executescript(SCHEMA)


def record_run(data_snapshot: dict, llm_response: dict, alert_sent: bool) -> int:
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO runs (timestamp, data_snapshot, llm_response, alert_sent) VALUES (?, ?, ?, ?)",
            (_now(), json.dumps(data_snapshot, default=str), json.dumps(llm_response, default=str), int(alert_sent)),
        )
        return int(cur.lastrowid)


def active_alerts() -> list[dict]:
    """Alerts that are still within their dedup window (not yet re-armed)."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT signal_category, severity, timestamp, rearm_at, evidence_hash "
            "FROM alerts WHERE rearm_at IS NULL OR rearm_at > ? ORDER BY timestamp DESC",
            (_now(),),
        ).fetchall()
    return [dict(r) for r in rows]


def should_suppress(signal_category: str, severity: str, evidence: Any) -> bool:
    """Apply dedup rules.

    Suppress when an alert in the same category is still within its rearm window
    AND the new alert is neither a severity escalation nor backed by materially
    different evidence (different hash).
    """
    if severity not in SEVERITY_RANK:
        return False
    new_rank = SEVERITY_RANK[severity]
    new_hash = _evidence_hash(evidence)
    cutoff = _now()
    with _connect() as conn:
        prior = conn.execute(
            "SELECT severity, evidence_hash FROM alerts "
            "WHERE signal_category = ? AND (rearm_at IS NULL OR rearm_at > ?) "
            "ORDER BY timestamp DESC LIMIT 1",
            (signal_category, cutoff),
        ).fetchone()
    if prior is None:
        return False
    prior_rank = SEVERITY_RANK.get(prior["severity"], 0)
    if new_rank > prior_rank:
        return False
    if new_hash != prior["evidence_hash"]:
        # Critical signals can always fire on materially-different evidence.
        if severity == "critical":
            return False
    return True


def record_alert(signal_category: str, severity: str, evidence: Any) -> int:
    rearm_at = (datetime.now(timezone.utc) + timedelta(days=DEDUP_REARM_DAYS)).isoformat()
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO alerts (timestamp, signal_category, severity, evidence_hash, rearm_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (_now(), signal_category, severity, _evidence_hash(evidence), rearm_at),
        )
        return int(cur.lastrowid)


def mark_headlines_seen(urls: Iterable[str]) -> None:
    ts = _now()
    with _connect() as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO seen_headlines (url, first_seen) VALUES (?, ?)",
            [(u, ts) for u in urls if u],
        )


def previously_seen(urls: Iterable[str]) -> set[str]:
    url_list = [u for u in urls if u]
    if not url_list:
        return set()
    placeholders = ",".join("?" for _ in url_list)
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT url FROM seen_headlines WHERE url IN ({placeholders})",
            url_list,
        ).fetchall()
    return {r["url"] for r in rows}
