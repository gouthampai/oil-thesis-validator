"""Pull recent headlines from configured RSS feeds, with a 48-hour cutoff."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from time import mktime
from typing import Any

import feedparser

from config import RSS_FEEDS, RSS_LOOKBACK_HOURS

log = logging.getLogger(__name__)


def _entry_published(entry: Any) -> datetime | None:
    parsed = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if not parsed:
        return None
    try:
        return datetime.fromtimestamp(mktime(parsed), tz=timezone.utc)
    except (OverflowError, ValueError):
        return None


def fetch_headlines(lookback_hours: int = RSS_LOOKBACK_HOURS) -> list[dict[str, Any]]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for source_name, url in RSS_FEEDS:
        log.info("Fetching RSS: %s", source_name)
        try:
            feed = feedparser.parse(url)
        except Exception as e:  # noqa: BLE001
            log.warning("RSS fetch failed for %s: %s", source_name, e)
            continue

        if getattr(feed, "bozo", 0) and not feed.entries:
            log.warning("RSS feed %s parsed with errors and no entries", source_name)
            continue

        kept = 0
        skipped_old = 0
        skipped_dup = 0
        skipped_invalid = 0
        for entry in feed.entries:
            published = _entry_published(entry)
            if published and published < cutoff:
                skipped_old += 1
                continue
            link = getattr(entry, "link", None)
            title = getattr(entry, "title", None)
            if not link or not title:
                skipped_invalid += 1
                continue
            if link in seen_urls:
                skipped_dup += 1
                continue
            seen_urls.add(link)
            title_clean = title.strip()
            log.debug("  + [%s] %s", source_name, title_clean[:120])
            items.append(
                {
                    "source": source_name,
                    "title": title_clean,
                    "summary": (getattr(entry, "summary", "") or "").strip()[:600],
                    "url": link,
                    "published": published.isoformat() if published else None,
                }
            )
            kept += 1

        log.info(
            "  %s: kept=%d (skipped: %d>%dh old, %d dup, %d invalid) of %d entries",
            source_name, kept, skipped_old, lookback_hours, skipped_dup, skipped_invalid, len(feed.entries),
        )

    items.sort(key=lambda x: x.get("published") or "", reverse=True)
    log.info("RSS total: %d unique headlines across %d feeds", len(items), len(RSS_FEEDS))
    return items
