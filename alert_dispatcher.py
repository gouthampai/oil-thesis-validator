"""Dispatch alerts via Telegram bot — by tier."""

from __future__ import annotations

import html
import logging
from typing import Any

import requests

from config import (
    CRITICAL_SIGNALS,
    IMPORTANT_SIGNALS,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
)

log = logging.getLogger(__name__)

# Telegram caps a single message at 4096 chars; leave headroom for HTML tags.
TELEGRAM_MAX_CHARS = 3800
TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"


def tier_for(signal_category: str, severity: str) -> str:
    if severity == "critical" or signal_category in CRITICAL_SIGNALS:
        return "critical"
    if severity == "important" or signal_category in IMPORTANT_SIGNALS:
        return "important"
    return "monitoring"


def _esc(value: Any) -> str:
    """HTML-escape user/LLM-supplied content for Telegram parse_mode=HTML."""
    return html.escape(str(value), quote=False)


def _format_telegram(tier: str, llm_response: dict[str, Any]) -> str:
    cat = llm_response.get("signal_category", "unknown")
    severity = llm_response.get("severity", "?")
    confidence = llm_response.get("confidence", "?")
    reasoning = (llm_response.get("reasoning") or "").strip()
    action = (llm_response.get("recommended_action") or "").strip()
    evidence = llm_response.get("evidence") or []

    header = f"<b>[{_esc(tier.upper())}] SELL SIGNAL — {_esc(cat)}</b>"
    meta = f"severity: {_esc(severity)} | confidence: {_esc(confidence)}"

    ev_lines = []
    for e in evidence[:5]:
        if "headline" in e:
            line = f"• {_esc(e.get('source', '?'))}: {_esc(e['headline'])}"
            if e.get("url"):
                # URL outside escaped content so Telegram auto-links it.
                line += f"\n  {e['url']}"
            ev_lines.append(line)
        elif "metric" in e:
            ev_lines.append(
                f"• {_esc(e.get('source', '?'))} {_esc(e['metric'])}={_esc(e.get('value'))}"
            )
        elif "relevance" in e:
            ev_lines.append(f"• {_esc(e['relevance'])}")

    parts = [header, meta, ""]
    if reasoning:
        parts += ["<i>Reasoning</i>", _esc(reasoning), ""]
    if ev_lines:
        parts += ["<i>Evidence</i>", *ev_lines, ""]
    if action:
        parts += ["<i>Action</i>", _esc(action)]

    return "\n".join(parts)[:TELEGRAM_MAX_CHARS]


def send_telegram(message: str) -> bool:
    if not (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID):
        log.warning("Telegram not configured; skipping")
        return False
    try:
        r = requests.post(
            TELEGRAM_API.format(token=TELEGRAM_BOT_TOKEN),
            json={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=10,
        )
        r.raise_for_status()
        return True
    except Exception as e:  # noqa: BLE001
        log.error("Telegram send failed: %s", e)
        return False


def dispatch(llm_response: dict[str, Any]) -> dict[str, bool]:
    """Dispatch per tier. Returns a per-channel success map."""
    category = llm_response.get("signal_category") or "unknown"
    severity = llm_response.get("severity") or "monitoring"
    tier = tier_for(category, severity)
    telegram_msg = _format_telegram(tier, llm_response)

    result: dict[str, bool] = {"telegram": False}
    if tier in ("critical", "important"):
        result["telegram"] = send_telegram(telegram_msg)
    else:  # monitoring — suppressed per spec; daily digest is a phase-2 item
        log.info("Monitoring-tier alert suppressed (no individual dispatch): %s", category)
    return result


def send_test_message() -> bool:
    """Send a representative sample alert to Telegram to verify delivery + formatting."""
    sample = {
        "signal_category": "dry_run_test",
        "severity": "important",
        "confidence": "n/a",
        "reasoning": "This is a test message from oil-thesis-validator --dry-run. "
                     "If you can read this in Telegram, your bot token, chat ID, and "
                     "HTML formatting all work.",
        "recommended_action": "No action — this is only a connectivity check.",
        "evidence": [
            {"source": "self", "metric": "telegram_delivery", "value": "ok"},
            {"source": "self", "headline": "Sample headline with link",
             "url": "https://example.com/dry-run"},
        ],
    }
    msg = _format_telegram("test", sample)
    sent = send_telegram(msg)
    if sent:
        log.info("Dry-run test message sent to Telegram.")
    else:
        log.error("Dry-run test message failed to send (check TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID).")
    return sent
