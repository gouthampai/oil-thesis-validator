"""Constants, thresholds, RSS sources, and env loading."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent

# Override MONITOR_DB_PATH to point at a mounted volume in containerized
# deployments (e.g. /data/monitor_state.db). Defaults to a file next to the
# source for local development.
DB_PATH = Path(os.getenv("MONITOR_DB_PATH") or (PROJECT_ROOT / "monitor_state.db"))
LOG_DIR = PROJECT_ROOT / "logs"
LOG_PATH = LOG_DIR / "monitor.log"

# Anthropic
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
CLAUDE_MODEL = "claude-sonnet-4-6"
CLAUDE_MAX_TOKENS = 2048

# Data API keys
FRED_API_KEY = os.getenv("FRED_API_KEY")
EIA_API_KEY = os.getenv("EIA_API_KEY")
ALPHA_VANTAGE_API_KEY = os.getenv("ALPHA_VANTAGE_API_KEY")

# Telegram (bot-based delivery; create the bot via @BotFather)
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# FRED series we care about
FRED_SERIES = {
    "DGS10": "10-year Treasury yield",
    "DFII10": "10-year TIPS yield",
    "DTWEXBGS": "Broad trade-weighted dollar index",
    "CPIAUCSL": "CPI (monthly)",
    "T10YIE": "10-year breakeven inflation",
}

# EIA series IDs (v2 API)
EIA_SERIES = {
    "PET.RBRTE.D": "Brent spot price (daily)",
    "PET.RWTC.D": "WTI spot price (daily)",
    "PET.WGFUPUS2.W": "US finished motor gasoline product supplied (weekly)",
    "PET.WCRSTUS1.W": "US crude oil ending stocks (weekly)",
}

# Tickers for Alpha Vantage / yfinance backup
EQUITY_TICKERS = ["GLD", "FRO", "INSW", "CCJ", "OKLO", "XLE", "CNQ"]

# RSS feeds (last 48h cutoff applied at fetch time)
RSS_FEEDS = [
    ("Reuters Energy (Google News)", "https://news.google.com/rss/search?q=site:reuters.com+energy&hl=en-US&gl=US&ceid=US:en"),
    ("Bloomberg Markets (Google News)", "https://news.google.com/rss/search?q=site:bloomberg.com+markets&hl=en-US&gl=US&ceid=US:en"),
    ("FT Energy (Google News)", "https://news.google.com/rss/search?q=site:ft.com+energy&hl=en-US&gl=US&ceid=US:en"),
    ("EIA Press Releases", "https://www.eia.gov/rss/press_rss.xml"),
    ("IAEA News", "https://www.iaea.org/feeds/topnews"),
    ("Oil Price", "https://oilprice.com/rss/main"),
    ("gCaptain", "https://gcaptain.com/feed/"),
]

RSS_LOOKBACK_HOURS = 48

# Deduplication / re-arm window (days)
DEDUP_REARM_DAYS = 7

# Threshold reference values (LLM uses these as context, not the system)
THRESHOLDS = {
    "dxy_breakout": 110.0,
    "tips_10y_breakout": 2.5,
    "war_risk_premium_drop_pct_wow": 25.0,
    "tanker_transit_monthly": 1500,
    "gasoline_demand_yoy_drop_pct": 5.0,
    "brent_demand_destruction_floor": 80.0,
}

# Alert tier mapping (signal_category -> tier)
CRITICAL_SIGNALS = {"hormuz_reopening", "iran_deal", "dollar_strength"}
IMPORTANT_SIGNALS = {"opec_flood", "fed_hawkish", "demand_destruction"}
