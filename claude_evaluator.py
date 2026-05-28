"""Build the prompt, call Claude, parse the JSON response defensively."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from anthropic import Anthropic

from config import ANTHROPIC_API_KEY, CLAUDE_MAX_TOKENS, CLAUDE_MODEL, THRESHOLDS
from thesis_prompt import SYSTEM_PROMPT

log = logging.getLogger(__name__)

_FALLBACK_RESPONSE: dict[str, Any] = {
    "signal_fired": False,
    "severity": None,
    "signal_category": None,
    "evidence": [],
    "reasoning": "LLM response could not be parsed; treating as no-signal.",
    "recommended_action": None,
    "confidence": "low",
}


def _build_user_message(
    data_snapshot: dict[str, Any],
    headlines: list[dict[str, Any]],
    previously_seen_urls: set[str],
    active_alerts: list[dict[str, Any]],
) -> str:
    annotated_headlines = []
    for h in headlines:
        annotated_headlines.append({**h, "previously_seen": h.get("url") in previously_seen_urls})

    payload = {
        "thresholds": THRESHOLDS,
        "active_alerts_in_dedup_window": active_alerts,
        "data": data_snapshot,
        "headlines_last_48h": annotated_headlines,
    }
    return (
        "Evaluate the snapshot below against the sell-signal framework. "
        "Return exactly one JSON object per the schema.\n\n"
        f"{json.dumps(payload, indent=2, default=str)}"
    )


def _parse_response(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    # Strip markdown fences if the model wrapped the JSON.
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        # Last-ditch: pull the first {...} block.
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            log.error("Could not locate JSON object in LLM response: %s", raw_text[:500])
            return dict(_FALLBACK_RESPONSE)
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as e:
            log.error("Failed to parse extracted JSON: %s | raw: %s", e, raw_text[:500])
            return dict(_FALLBACK_RESPONSE)

    if not isinstance(parsed, dict) or "signal_fired" not in parsed:
        log.error("LLM JSON missing required keys: %s", parsed)
        return dict(_FALLBACK_RESPONSE)

    parsed.setdefault("severity", None)
    parsed.setdefault("signal_category", None)
    parsed.setdefault("evidence", [])
    parsed.setdefault("reasoning", "")
    parsed.setdefault("recommended_action", None)
    parsed.setdefault("confidence", "low")
    return parsed


def evaluate(
    data_snapshot: dict[str, Any],
    headlines: list[dict[str, Any]],
    previously_seen_urls: set[str],
    active_alerts: list[dict[str, Any]],
) -> dict[str, Any]:
    if not ANTHROPIC_API_KEY:
        log.error("ANTHROPIC_API_KEY not set; cannot call Claude")
        return dict(_FALLBACK_RESPONSE) | {
            "reasoning": "ANTHROPIC_API_KEY missing; skipped evaluation.",
        }

    client = Anthropic(api_key=ANTHROPIC_API_KEY)
    user_message = _build_user_message(data_snapshot, headlines, previously_seen_urls, active_alerts)

    try:
        msg = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=CLAUDE_MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )
    except Exception as e:  # noqa: BLE001
        log.error("Anthropic API call failed: %s", e)
        return dict(_FALLBACK_RESPONSE) | {"reasoning": f"Anthropic API error: {e}"}

    text_blocks = [b.text for b in msg.content if getattr(b, "type", None) == "text"]
    raw_text = "\n".join(text_blocks).strip()
    return _parse_response(raw_text)
