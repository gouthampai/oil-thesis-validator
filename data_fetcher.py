"""Pull market/macro data from FRED, EIA, Alpha Vantage, and yfinance.

Every external call is wrapped — failures log and continue with partial data
rather than crashing the run.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from config import (
    ALPHA_VANTAGE_API_KEY,
    EIA_API_KEY,
    EIA_SERIES,
    EQUITY_TICKERS,
    FRED_API_KEY,
    FRED_SERIES,
)

log = logging.getLogger(__name__)

EIA_BASE = "https://api.eia.gov/v2/seriesid/{series_id}"
ALPHA_VANTAGE_BASE = "https://www.alphavantage.co/query"


def _safe(label: str, fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as e:  # noqa: BLE001 - intentional: log and continue
        log.warning("%s failed: %s", label, e)
        return None


def fetch_fred() -> dict[str, Any]:
    if not FRED_API_KEY:
        log.warning("FRED_API_KEY not set; skipping FRED")
        return {}
    try:
        from fredapi import Fred
    except ImportError:
        log.warning("fredapi not installed")
        return {}
    fred = Fred(api_key=FRED_API_KEY)
    out: dict[str, Any] = {}
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    for series_id, label in FRED_SERIES.items():
        result = _safe(f"FRED {series_id}", fred.get_series, series_id, observation_start=cutoff)
        if result is None or result.empty:
            continue
        s = result.dropna()
        if s.empty:
            continue
        latest_val = float(s.iloc[-1])
        week_ago = float(s.iloc[max(0, len(s) - 6)])
        month_ago = float(s.iloc[0])
        out[series_id] = {
            "label": label,
            "latest": latest_val,
            "latest_date": str(s.index[-1].date()),
            "week_ago": week_ago,
            "month_ago": month_ago,
            "change_wow_pct": _pct_change(week_ago, latest_val),
            "change_mom_pct": _pct_change(month_ago, latest_val),
        }
    return out


def fetch_eia() -> dict[str, Any]:
    if not EIA_API_KEY:
        log.warning("EIA_API_KEY not set; skipping EIA")
        return {}
    out: dict[str, Any] = {}
    for series_id, label in EIA_SERIES.items():
        data = _safe(
            f"EIA {series_id}",
            lambda sid=series_id: requests.get(
                EIA_BASE.format(series_id=sid),
                params={"api_key": EIA_API_KEY, "length": 30},
                timeout=15,
            ).json(),
        )
        if not data or "response" not in data:
            continue
        rows = data["response"].get("data", [])
        if not rows:
            continue
        # EIA returns most-recent-first; values vary by series shape.
        latest = rows[0]
        value_key = next((k for k in ("value", "v") if k in latest), None)
        period_key = next((k for k in ("period", "date") if k in latest), None)
        if not value_key or not period_key:
            continue
        try:
            latest_val = float(latest[value_key])
        except (TypeError, ValueError):
            continue
        out[series_id] = {
            "label": label,
            "latest": latest_val,
            "latest_period": latest[period_key],
            "recent": [
                {"period": r.get(period_key), "value": r.get(value_key)}
                for r in rows[:10]
            ],
        }
    return out


def fetch_alpha_vantage_quotes() -> dict[str, Any]:
    if not ALPHA_VANTAGE_API_KEY:
        return {}
    out: dict[str, Any] = {}
    for ticker in EQUITY_TICKERS:
        data = _safe(
            f"AlphaVantage {ticker}",
            lambda t=ticker: requests.get(
                ALPHA_VANTAGE_BASE,
                params={
                    "function": "GLOBAL_QUOTE",
                    "symbol": t,
                    "apikey": ALPHA_VANTAGE_API_KEY,
                },
                timeout=15,
            ).json(),
        )
        if not data:
            continue
        quote = data.get("Global Quote") or {}
        if not quote:
            continue
        try:
            out[ticker] = {
                "price": float(quote.get("05. price", 0)),
                "change_pct": quote.get("10. change percent", "").rstrip("%"),
                "latest_day": quote.get("07. latest trading day"),
            }
        except (TypeError, ValueError):
            continue
    return out


def fetch_yfinance_backup(tickers: list[str] | None = None) -> dict[str, Any]:
    tickers = tickers or EQUITY_TICKERS
    try:
        import yfinance as yf
    except ImportError:
        log.warning("yfinance not installed")
        return {}
    out: dict[str, Any] = {}
    for t in tickers:
        hist = _safe(f"yfinance {t}", lambda sym=t: yf.Ticker(sym).history(period="1mo"))
        if hist is None or hist.empty:
            continue
        close = hist["Close"].dropna()
        if close.empty:
            continue
        latest = float(close.iloc[-1])
        week_ago = float(close.iloc[max(0, len(close) - 6)])
        month_ago = float(close.iloc[0])
        out[t] = {
            "latest": latest,
            "week_ago": week_ago,
            "month_ago": month_ago,
            "change_wow_pct": _pct_change(week_ago, latest),
            "change_mom_pct": _pct_change(month_ago, latest),
            "latest_date": str(close.index[-1].date()),
        }
    return out


def _pct_change(old: float, new: float) -> float | None:
    if old is None or old == 0:
        return None
    return round(((new - old) / old) * 100.0, 3)


def fetch_all() -> dict[str, Any]:
    """Run all fetchers and return a merged snapshot. Missing sources are absent keys."""
    fred = fetch_fred()
    eia = fetch_eia()
    av = fetch_alpha_vantage_quotes()
    # Use yfinance to fill any equities AV failed to return.
    missing = [t for t in EQUITY_TICKERS if t not in av]
    yf_data = fetch_yfinance_backup(missing) if missing else {}
    snapshot = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "fred": fred,
        "eia": eia,
        "equities_alpha_vantage": av,
        "equities_yfinance": yf_data,
    }
    return snapshot
