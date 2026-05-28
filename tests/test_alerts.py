"""Tier routing + dispatch behavior."""

from alert_dispatcher import _format_telegram, dispatch, tier_for


def test_tier_for_critical_severity():
    assert tier_for("iran_deal", "critical") == "critical"


def test_tier_for_critical_category_even_if_severity_low():
    # Category in CRITICAL_SIGNALS escalates the tier.
    assert tier_for("hormuz_reopening", "monitoring") == "critical"


def test_tier_for_important():
    assert tier_for("opec_flood", "important") == "important"


def test_tier_for_monitoring():
    assert tier_for("unknown_cat", "monitoring") == "monitoring"


def test_format_telegram_includes_key_fields():
    msg = _format_telegram(
        "critical",
        {
            "signal_category": "dollar_strength",
            "severity": "critical",
            "confidence": "high",
            "reasoning": "DXY at 112 for 14 days",
            "recommended_action": "Trim 50%",
            "evidence": [
                {"source": "FRED", "metric": "DXY", "value": 112.3},
                {"source": "Reuters", "headline": "Dollar strength persists", "url": "https://r.example/x"},
            ],
        },
    )
    assert "CRITICAL" in msg
    assert "dollar_strength" in msg
    assert "DXY=112.3" in msg
    assert "Trim 50%" in msg
    assert "https://r.example/x" in msg
    assert "<b>" in msg  # HTML parse mode tags present


def test_format_telegram_escapes_html_special_chars():
    msg = _format_telegram(
        "important",
        {
            "signal_category": "opec_flood",
            "severity": "important",
            "confidence": "high",
            "reasoning": "Production <up> by >1mbd & holding",
            "recommended_action": "",
            "evidence": [],
        },
    )
    # User-supplied text must be escaped so Telegram HTML parser does not choke.
    assert "&lt;up&gt;" in msg
    assert "&gt;1mbd" in msg
    assert "&amp;" in msg


def test_dispatch_monitoring_returns_empty_result():
    resp = {
        "signal_fired": True,
        "signal_category": "unknown_cat",
        "severity": "monitoring",
        "evidence": [],
        "reasoning": "...",
        "recommended_action": None,
        "confidence": "low",
    }
    result = dispatch(resp)
    assert result["telegram"] is False
