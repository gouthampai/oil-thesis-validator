# Sell Signal Monitor: Implementation Spec

## Project Goal

Build a Python-based monitoring system that runs on a schedule, checks for major sell signals against a defined macro thesis, and sends alerts only when meaningful signals fire. The system should be asymmetrically tuned: silent most of the time, loud when major events occur.

## Core Design Principles

- **Silence is the default.** The system should produce no alerts on routine days. Most checks should result in no action.
- **Alert only on substance.** Distinguish actual events from rhetoric. "Iran open to talks" is not a signal. "Iran signs framework agreement with IAEA inspections" is a signal.
- **Fail quietly.** Data source errors should log and continue, not crash. The system should be more reliable than informative.
- **The LLM evaluates, doesn't decide.** Thresholds and trigger definitions are explicit in code. The LLM categorizes evidence against pre-defined triggers.
- **Deduplicate aggressively.** Same signal firing repeatedly should produce one alert, not many.

## Architecture Overview

A single Python application running on a 6-hour schedule (4 times daily) via cron or cloud scheduler. Each run:

1. Pulls current data from defined sources
2. Pulls recent headlines from RSS feeds
3. Loads previous state from local SQLite database
4. Sends data + headlines + thesis framework to Claude API for evaluation
5. Parses structured response
6. Dispatches alerts only if new signals fired (not previously alerted)
7. Updates state database

## Thesis Framework (Embedded in System Prompt)

The system monitors for major sell signals against this macro thesis:

**Thesis:** Strait of Hormuz disruption is structurally elevating oil prices and stressing the petrodollar system, creating opportunities in energy producers, tankers, gold, and uranium. The thesis breaks if Hormuz reopens cleanly, Iran-US reaches comprehensive deal, OPEC floods supply, demand destruction overwhelms supply premium, Fed pivots aggressively hawkish on falling inflation expectations, or dollar strengthens decisively.

**Critical sell signals to monitor:**

1. **Hormuz reopening** — Formal US-Iran agreement on transit, major shipping company announcement of resumed normal transit, war risk insurance premiums dropping >25% week-over-week, tanker transit counts exceeding 1,500/month sustained.

2. **Iran-US comprehensive deal** — Not ceasefire rhetoric. Actual framework agreement with IAEA verification, sanctions relief executive orders, Iranian oil exports returning to pre-conflict levels.

3. **OPEC supply flood** — Saudi unilateral production increase announcement, UAE post-OPEC ramp commitments with specific volume numbers, OPEC+ formal disarray with members defecting from production discipline.

4. **Fed aggressive hawkish pivot** — Surprise inter-meeting rate hike, FOMC language shift to clearly hawkish between meetings, 10-year TIPS yield breaking above 2.5% with simultaneously falling breakeven inflation.

5. **Demand destruction** — Two consecutive monthly EIA reports showing US gasoline demand down 5%+ YoY, major global PMIs (US, China) breaking into contractionary territory simultaneously, Brent dropping below $80 on demand concerns rather than supply resolution.

6. **Dollar strength** — DXY breaking above 110 and holding for more than two weeks.

## Data Sources

### Free APIs (priority)

- **FRED API** (fred.stlouisfed.org) — Free with registration. Pull:
  - DGS10 (10-year Treasury yield)
  - DFII10 (10-year TIPS yield)
  - DTWEXBGS or similar (dollar index)
  - CPIAUCSL (CPI, monthly)
  - T10YIE (10-year breakeven inflation)

- **EIA API** (eia.gov/opendata) — Free with registration. Pull:
  - Weekly petroleum data (gasoline demand, crude inventories)
  - Daily Brent and WTI spot prices
  - Monthly petroleum supply data

- **Alpha Vantage** (alphavantage.co) — Free tier. Pull:
  - GLD, FRO, INSW, CCJ, OKLO, XLE, CNQ current prices and recent changes
  - Use for backup price data if EIA fails

- **yfinance** (Python package, no key required) — Backup for any market data above.

### RSS Feeds

Pull recent headlines (last 24 hours) from:

- Reuters Energy: https://www.reutersagency.com/feed/?best-topics=energy&post_type=best
- Bloomberg Markets (via Google News RSS as proxy if direct feed unavailable)
- FT Energy section
- EIA press releases
- IAEA news feed
- Oil Price (oilprice.com) RSS
- gCaptain (shipping/maritime news) RSS

Use feedparser package. Pull headline + summary + URL only, not full text.

## API Integration

### Anthropic API

Use the Anthropic Python SDK. Model: `claude-sonnet-4-6` (good balance of capability and cost for this use case).

System prompt should contain:
- The full thesis framework above
- The critical sell signals list
- Instructions for distinguishing substance from rhetoric
- Required output format (structured JSON)

User message should contain:
- Current data snapshot (all metrics)
- Week-ago and month-ago comparisons
- Recent headlines from RSS feeds (deduplicated by URL)
- Previously alerted signals (to avoid re-alerting)

### Required Output Format

The LLM must return JSON in this exact structure:

```json
{
  "signal_fired": false,
  "severity": null,
  "signal_category": null,
  "evidence": [],
  "reasoning": "Brief explanation of why no signal fired or what triggered the signal",
  "recommended_action": null,
  "confidence": "low|medium|high"
}
```

When a signal fires:

```json
{
  "signal_fired": true,
  "severity": "critical|important|monitoring",
  "signal_category": "hormuz_reopening|iran_deal|opec_flood|fed_hawkish|demand_destruction|dollar_strength",
  "evidence": [
    {"source": "Reuters", "headline": "...", "url": "...", "relevance": "Direct evidence of..."},
    {"source": "FRED", "metric": "DXY", "value": 112.3, "relevance": "Above 110 threshold"}
  ],
  "reasoning": "Multiple data points indicate...",
  "recommended_action": "Trim tanker positions by 50%, hold producer positions pending confirmation",
  "confidence": "high"
}
```

Parse defensively — wrap in try/except and log raw response if JSON parsing fails. Don't crash the run.

## State Management

Use SQLite (built into Python). Single file: `monitor_state.db`. The path is overridable via the `MONITOR_DB_PATH` env var so containerized deployments can write to a mounted persistent volume (e.g. `/data/monitor_state.db`); without this the dedup state resets on every container restart and signals re-fire. Schema:

```sql
CREATE TABLE runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  timestamp TEXT NOT NULL,
  data_snapshot TEXT NOT NULL,  -- JSON
  llm_response TEXT NOT NULL,   -- JSON
  alert_sent INTEGER DEFAULT 0
);

CREATE TABLE alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  timestamp TEXT NOT NULL,
  signal_category TEXT NOT NULL,
  severity TEXT NOT NULL,
  evidence_hash TEXT NOT NULL,  -- For deduplication
  acknowledged INTEGER DEFAULT 0,
  rearm_at TEXT  -- Timestamp after which this signal can fire again
);

CREATE TABLE seen_headlines (
  url TEXT PRIMARY KEY,
  first_seen TEXT NOT NULL
);
```

## Deduplication Logic

- Same signal_category cannot fire within 7 days of previous alert, unless severity escalates from "monitoring" to "important" or "critical".
- After 7 days, signal re-arms automatically.
- Headlines seen in previous runs should be marked but still passed to LLM (it might re-evaluate in light of new context). Use the `seen_headlines` table to add a "previously seen" flag in the data passed to the LLM.
- Critical alerts can always fire, even within deduplication window, if evidence is materially different.

## Alert Dispatch

Two-tier system. Both tiers dispatch to the same channel (Telegram); differentiation is in the message header tag (`[CRITICAL]` vs `[IMPORTANT]`), not in channel selection. Every run — alert or not — also persists the full LLM response to `monitor_state.db`, which is the durable audit trail.

### Critical alerts
- Hormuz reopening confirmed
- Iran-US deal announced
- DXY breaks 110 sustained

Dispatch: Telegram bot message
Format: Multi-section Telegram message using `parse_mode=HTML` (header with `[CRITICAL]` tag and category, severity/confidence line, reasoning, evidence list with URLs, recommended action).

### Important alerts
- OPEC supply flood signals
- Fed hawkish pivot signals
- Demand destruction signals

Dispatch: Telegram bot message
Format: Same multi-section Telegram payload, header tag is `[IMPORTANT]`.

### Monitoring alerts (optional, off by default)
- Single signals firing without confirmation
- Threshold approaches (e.g., DXY at 108)

Dispatch: Suppressed in v1. Phase-2 work could surface these via a separate command or summary view rather than dispatching individually.

Use environment variables for credentials (Telegram bot token + chat id). Never hardcode.

Telegram delivery uses the Bot API (`https://api.telegram.org/bot<TOKEN>/sendMessage`) via plain HTTP `POST`, so no Telegram SDK is required — the existing `requests` dependency is enough. LLM/user-supplied strings are HTML-escaped before being placed into the message body so the parser does not choke on `<`, `>`, or `&`. Setup is one-time: create a bot through `@BotFather`, send the bot a message from your account so it can reply, and grab the chat id from `getUpdates`. No business account, no approval queue, no per-message fees.

## Project Structure

```
sell_signal_monitor/
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
├── config.py              # Constants, thresholds, RSS URLs
├── main.py                # Entry point, orchestrates the run
├── data_fetcher.py        # Pulls from FRED, EIA, Alpha Vantage, yfinance
├── rss_fetcher.py         # Pulls and parses RSS feeds
├── claude_evaluator.py    # Constructs prompt, calls API, parses response
├── state_manager.py       # SQLite read/write
├── alert_dispatcher.py    # Telegram bot dispatch
├── thesis_prompt.py       # System prompt content (the thesis framework)
├── tests/
│   ├── test_data_fetcher.py
│   ├── test_evaluator.py
│   └── test_alerts.py
└── logs/
    └── monitor.log
```

## Required Environment Variables

```
ANTHROPIC_API_KEY=
FRED_API_KEY=
EIA_API_KEY=
ALPHA_VANTAGE_API_KEY=
TELEGRAM_BOT_TOKEN=      # From @BotFather
TELEGRAM_CHAT_ID=        # Your numeric chat id (see Alert Dispatch section)
MONITOR_DB_PATH=         # Optional. Override for containerized deployments (e.g. /data/monitor_state.db)
```

## Dependencies

Suggested `requirements.txt`:

```
anthropic>=0.40.0
requests>=2.31.0
feedparser>=6.0.10
yfinance>=0.2.40
python-dotenv>=1.0.0
pydantic>=2.5.0
fredapi>=0.5.0
```

Telegram delivery uses the Bot API over plain HTTP via `requests`, so no extra Telegram SDK is needed.

## Implementation Notes

### Data fetching

- Wrap every external API call in try/except. Failed sources should log a warning and continue with available data, not crash.
- Cache responses for the duration of a single run to avoid duplicate calls.
- For FRED, fetch the last 30 days of each series so week-ago and month-ago comparisons are available.
- For RSS, limit to articles from the last 48 hours. Older content is noise.

### Prompt construction

- Include all data, even when values haven't changed much. The LLM needs context to assess significance.
- Include the deduplication history — tell the LLM which signals have already been flagged recently so it doesn't redundantly flag them.
- Be explicit in the system prompt: "If no major signal has clearly fired, return signal_fired: false. Do not invent signals to seem useful."
- Provide 2-3 examples in the prompt of substance vs. rhetoric distinctions.

### Testing

- Build with a `--dry-run` flag that runs the full pipeline but logs alerts instead of dispatching them. Use this for the first 2 weeks.
- Build with a `--backfill` flag that runs against historical data (recent news archives) to test how the system would have responded to known events.
- Unit test the JSON parsing — make sure malformed LLM responses don't crash the system.

### Scheduling

For initial deployment, run via cron every 6 hours:
```
0 */6 * * * cd /path/to/monitor && python main.py >> logs/cron.log 2>&1
```

For cloud deployment (Railway, Fly.io, etc.), use the platform's scheduler with the same cadence.

### Cost estimation

- Anthropic API: ~$0.50-2.00/month at 4 runs/day with reasonable prompt sizes
- Telegram: free (Bot API has no per-message cost at this volume)
- Hosting: $0-5/month (Railway free tier sufficient)
- Total: <$10/month operating cost

## Acceptance Criteria

The system is considered functional when:

1. It runs successfully on schedule without manual intervention for 7 consecutive days
2. It produces no alerts on at least 5 of those 7 days (silence is default)
3. JSON parsing succeeds on >95% of LLM responses
4. All four free data APIs (FRED, EIA, Alpha Vantage, yfinance backup) integrate successfully
5. At least one RSS feed reliably returns headlines per run
6. Test alert dispatch (manual trigger) successfully delivers a Telegram message
7. State database correctly deduplicates: same signal does not alert twice within 7 days

## Phase 2 Enhancements (Not Required for v1)

These can be deferred:

- Web dashboard showing recent runs and alert history
- Backtesting framework against historical news
- Multiple thesis frameworks (extend beyond energy/macro)
- Position-level integration (read brokerage holdings, suggest specific trades)
- Cluster detection logic (flag when 2+ signals fire within a week)
- Sentiment scoring on headline volume even when individual signals don't fire

## Open Questions for Implementer

These can be decided during implementation:

1. Should the system use a single Claude API call per run, or split into "data interpretation" and "alert decision" calls? Single call is simpler; split allows better separation of concerns.

2. How aggressive should the headline filtering be before sending to Claude? Could pre-filter for keywords (Iran, Hormuz, Fed, OPEC, oil) to reduce token usage, but risks missing tangential context.

3. Should monitoring-tier alerts be enabled in v1, or just critical and important? Recommend disabled initially to avoid noise during tuning.

4. What's the right default for the rearm window? 7 days is the starting recommendation, but might need adjustment based on observed signal patterns.

## Reference Context

The signal framework above derives from analysis of the May 2026 Strait of Hormuz conflict situation. Key context for the implementer:

- The thesis is energy/macro focused. The system is not a general-purpose news monitor.
- The user has existing positions in: GLD, OKLO, XLE, CNQ, CCJ, FRO, INSW (the energy book this monitors).
- The user also holds tech positions (NVDA, AMD, INTC, AMZN, ASTS, RKLB, HOOD) but these are NOT what this system monitors. Stay focused on the energy/macro thesis.
- The user prefers asymmetric monitoring: tolerant of false negatives on buy/hold side, intolerant of false negatives on sell side. Better to miss a buy opportunity than miss a major sell signal.

---

*This spec is intentionally complete but not prescriptive on implementation details. Claude Code should make reasonable engineering decisions on code organization, error handling, and testing approaches within the constraints above.*