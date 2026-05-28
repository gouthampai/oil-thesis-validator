# Sell Signal Monitor

A Python monitor that runs every 6 hours, evaluates current data and recent
headlines against an embedded macro/energy thesis (Strait of Hormuz, dollar,
Fed, OPEC, Iran), and dispatches alerts only when a major sell signal fires.

Silence is the default. See `info.md` for the full spec.

## Setup

This project uses [uv](https://docs.astral.sh/uv/) for package management.

```bash
# install deps (creates .venv automatically)
uv sync

# copy env template and fill in keys
cp .env.example .env
# edit .env
```

Required for a real run: `ANTHROPIC_API_KEY`. Data fetchers gracefully skip
when their key is missing; the LLM still evaluates what's available.

### Telegram alerts

The dispatcher sends critical + important alerts via Telegram. Telegram is the
only delivery channel — the full LLM response is also persisted to
`monitor_state.db` for audit. Telegram is free, has no per-message cost, and
needs no provider approval.

1. In Telegram, open `@BotFather`, run `/newbot`, give it a name and username,
   and copy the bot token it returns.
2. Open a chat with your new bot and send any message (this is required so the
   bot has permission to message you back).
3. Visit `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser and
   look for `"chat":{"id": <number>}` — that number is your `TELEGRAM_CHAT_ID`.
4. Set in `.env`:
   - `TELEGRAM_BOT_TOKEN` — the token from step 1
   - `TELEGRAM_CHAT_ID` — the id from step 3

## Run

```bash
# Send a test message to Telegram (skips the monitoring pipeline) — use to
# verify TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID and HTML formatting.
uv run python main.py --dry-run

# One real run
uv run python main.py

# Verbose logging
uv run python main.py --dry-run -v
```

State is persisted to `monitor_state.db` (SQLite) and logs to `logs/monitor.log`.
Set `MONITOR_DB_PATH` in `.env` to relocate the database file — required when
running in a container so the state can live on a mounted volume (see below).

## Tests

```bash
uv run pytest -q
```

## Scheduling

### Local (Windows Task Scheduler)

Create a 6-hour recurring task pointing at:

```
"C:\path\to\uv.exe" run --project C:\path\to\oil-thesis-validator python main.py
```

### Linux/macOS cron

```
0 */6 * * * cd /path/to/oil-thesis-validator && uv run python main.py >> logs/cron.log 2>&1
```

### Cloud (Railway / Fly.io)

Use the platform's scheduler with the same 6-hour cadence. The container
filesystem is ephemeral, so attach a persistent volume and point the app at it:

```
MONITOR_DB_PATH=/data/monitor_state.db
```

- **Fly.io:** `fly volumes create monitor_data --size 1`, then mount it at
  `/data` in `fly.toml`.
- **Railway / Render:** attach a Volume/Disk in the dashboard and mount it at
  `/data`.

Without this the dedup history and seen-headlines table reset on every redeploy
and signals can re-fire.

## Layout

```
config.py             # constants, thresholds, env vars, source lists
thesis_prompt.py      # system prompt (thesis + signal definitions)
data_fetcher.py       # FRED, EIA, Alpha Vantage, yfinance (defensive)
rss_fetcher.py        # RSS pulls with 48h cutoff
claude_evaluator.py   # Anthropic API + robust JSON parsing
state_manager.py      # SQLite: runs, alerts (dedup), seen_headlines
alert_dispatcher.py   # tiered dispatch: Telegram
main.py               # orchestrator entry point
tests/                # pytest suite
```

## Deduplication

A signal in the same category is suppressed for `DEDUP_REARM_DAYS` (default 7)
unless the severity escalates or — for critical signals — the evidence is
materially different. Knobs live in `config.py` and `state_manager.py`.
