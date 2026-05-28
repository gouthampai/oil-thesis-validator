"""Entry point: orchestrates one monitoring run."""

from __future__ import annotations

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler

import alert_dispatcher
import claude_evaluator
import data_fetcher
import rss_fetcher
import state_manager
from config import LOG_DIR, LOG_PATH


def _setup_logging(verbose: bool) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    level = logging.DEBUG if verbose else logging.INFO
    fmt = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()
    root.addHandler(RotatingFileHandler(LOG_PATH, maxBytes=2_000_000, backupCount=5))
    root.addHandler(logging.StreamHandler(sys.stdout))
    for h in root.handlers:
        h.setFormatter(logging.Formatter(fmt))


def run_once() -> dict:
    log = logging.getLogger("main")
    state_manager.init_db()

    log.info("Fetching market data...")
    data_snapshot = data_fetcher.fetch_all()

    log.info("Fetching RSS headlines...")
    headlines = rss_fetcher.fetch_headlines()
    log.info("Fetched %d headlines from RSS", len(headlines))

    headline_urls = [h["url"] for h in headlines if h.get("url")]
    previously_seen = state_manager.previously_seen(headline_urls)
    active_alerts = state_manager.active_alerts()

    log.info("Calling Claude evaluator...")
    #llm_response = {}
    llm_response = claude_evaluator.evaluate(
        data_snapshot=data_snapshot,
        headlines=headlines,
        previously_seen_urls=previously_seen,
        active_alerts=active_alerts,
    )
    log.info(
        "LLM verdict: signal_fired=%s severity=%s category=%s confidence=%s",
        llm_response.get("signal_fired"),
        llm_response.get("severity"),
        llm_response.get("signal_category"),
        llm_response.get("confidence"),
    )

    alert_sent = False
    if llm_response.get("signal_fired"):
        category = llm_response.get("signal_category") or "unknown"
        severity = llm_response.get("severity") or "monitoring"
        evidence = llm_response.get("evidence") or []
        if state_manager.should_suppress(category, severity, evidence):
            log.info("Suppressed by dedup window: %s (severity=%s)", category, severity)
        else:
            dispatch_result = alert_dispatcher.dispatch(llm_response)
            alert_sent = any(dispatch_result.values())
            state_manager.record_alert(category, severity, evidence)
            log.info("Dispatch result: %s", dispatch_result)

    state_manager.mark_headlines_seen(headline_urls)
    run_id = state_manager.record_run(data_snapshot, llm_response, alert_sent)
    log.info("Recorded run id=%d alert_sent=%s", run_id, alert_sent)
    return llm_response


def main() -> int:
    parser = argparse.ArgumentParser(description="Sell-signal monitor — one run")
    parser.add_argument("--dry-run", action="store_true", help="Send a test message to Telegram and exit (skips the monitoring pipeline)")
    parser.add_argument("--backfill", action="store_true", help="(Stub) Run against historical data — not yet implemented")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    _setup_logging(args.verbose)
    log = logging.getLogger("main")

    if args.backfill:
        log.warning("--backfill is a stub; no historical replay yet. Exiting cleanly.")
        return 0

    if args.dry_run:
        log.info("Dry run: sending test message to Telegram...")
        return 0 if alert_dispatcher.send_test_message() else 1

    try:
        run_once()
    except Exception as e:  # noqa: BLE001 - top-level guard
        log.exception("Unhandled error during run: %s", e)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
