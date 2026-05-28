"""Dedup logic is load-bearing — verify it directly."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

import state_manager as sm


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    db = tmp_path / "test_state.db"
    monkeypatch.setattr(sm, "DB_PATH", db)
    sm.init_db(db)

    # _connect uses DB_PATH default; ensure it picks up the patched one.
    real_connect = sm._connect

    @sm.contextmanager
    def patched_connect(db_path: Path = db):
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    monkeypatch.setattr(sm, "_connect", patched_connect)
    yield


def test_first_alert_is_not_suppressed():
    assert sm.should_suppress("iran_deal", "important", [{"x": 1}]) is False


def test_same_alert_within_window_is_suppressed():
    sm.record_alert("iran_deal", "important", [{"x": 1}])
    assert sm.should_suppress("iran_deal", "important", [{"x": 1}]) is True


def test_escalation_breaks_dedup():
    sm.record_alert("iran_deal", "monitoring", [{"x": 1}])
    # Same category + evidence but severity rose to "critical" -> must fire.
    assert sm.should_suppress("iran_deal", "critical", [{"x": 1}]) is False


def test_different_evidence_critical_breaks_dedup():
    sm.record_alert("iran_deal", "critical", [{"x": 1}])
    assert sm.should_suppress("iran_deal", "critical", [{"x": 2}]) is False


def test_different_evidence_non_critical_still_suppressed():
    # Per spec: only critical alerts always fire on materially-different evidence.
    sm.record_alert("opec_flood", "important", [{"x": 1}])
    assert sm.should_suppress("opec_flood", "important", [{"x": 2}]) is True


def test_seen_headlines_roundtrip():
    sm.mark_headlines_seen(["http://a", "http://b"])
    seen = sm.previously_seen(["http://a", "http://c"])
    assert seen == {"http://a"}
