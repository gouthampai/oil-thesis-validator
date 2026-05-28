"""Defensive JSON parsing is the contract the LLM can break — test it hard."""

from claude_evaluator import _FALLBACK_RESPONSE, _parse_response


def test_parses_clean_json_no_signal():
    raw = '{"signal_fired": false, "severity": null, "signal_category": null, "evidence": [], "reasoning": "quiet day", "recommended_action": null, "confidence": "high"}'
    parsed = _parse_response(raw)
    assert parsed["signal_fired"] is False
    assert parsed["confidence"] == "high"


def test_parses_signal_fired_json():
    raw = '{"signal_fired": true, "severity": "critical", "signal_category": "dollar_strength", "evidence": [{"source": "FRED", "metric": "DXY", "value": 112.3}], "reasoning": "DXY broke 110", "recommended_action": "trim", "confidence": "high"}'
    parsed = _parse_response(raw)
    assert parsed["signal_fired"] is True
    assert parsed["signal_category"] == "dollar_strength"
    assert parsed["evidence"][0]["value"] == 112.3


def test_strips_markdown_fences():
    raw = '```json\n{"signal_fired": false, "reasoning": "x", "confidence": "low"}\n```'
    parsed = _parse_response(raw)
    assert parsed["signal_fired"] is False


def test_extracts_embedded_json_block():
    raw = 'Here is my analysis:\n{"signal_fired": false, "reasoning": "x", "confidence": "low"}\nThanks.'
    parsed = _parse_response(raw)
    assert parsed["signal_fired"] is False


def test_garbage_returns_fallback():
    parsed = _parse_response("absolutely not json")
    assert parsed == _FALLBACK_RESPONSE


def test_missing_required_key_returns_fallback():
    parsed = _parse_response('{"severity": "critical"}')
    assert parsed == _FALLBACK_RESPONSE


def test_partial_response_gets_defaults():
    raw = '{"signal_fired": true, "signal_category": "iran_deal"}'
    parsed = _parse_response(raw)
    assert parsed["signal_fired"] is True
    assert parsed["severity"] is None
    assert parsed["evidence"] == []
    assert parsed["confidence"] == "low"
