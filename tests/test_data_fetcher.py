"""Test the defensive helpers in data_fetcher — full network calls are not unit tests."""

from data_fetcher import _pct_change, _safe, fetch_all


def test_pct_change_basic():
    assert _pct_change(100.0, 110.0) == 10.0


def test_pct_change_handles_zero():
    assert _pct_change(0.0, 5.0) is None


def test_pct_change_handles_none():
    assert _pct_change(None, 5.0) is None


def test_safe_swallows_exception_and_returns_none():
    def boom():
        raise RuntimeError("nope")

    assert _safe("test", boom) is None


def test_safe_passes_through_result():
    assert _safe("test", lambda: 42) == 42


def test_fetch_all_returns_dict_even_with_no_keys(monkeypatch):
    # No API keys set -> should still produce a dict with the expected shape, not crash.
    monkeypatch.setattr("data_fetcher.FRED_API_KEY", None)
    monkeypatch.setattr("data_fetcher.EIA_API_KEY", None)
    monkeypatch.setattr("data_fetcher.ALPHA_VANTAGE_API_KEY", None)
    # Block yfinance from doing real network by patching its fetcher.
    monkeypatch.setattr("data_fetcher.fetch_yfinance_backup", lambda *a, **kw: {})

    snap = fetch_all()
    assert "fred" in snap
    assert "eia" in snap
    assert "equities_alpha_vantage" in snap
    assert "equities_yfinance" in snap
    assert snap["fred"] == {}
    assert snap["eia"] == {}
