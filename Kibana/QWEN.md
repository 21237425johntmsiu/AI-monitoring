# Kibana Monitor -- QWEN Context

## Project Overview

This directory contains the **Kibana dashboard monitoring and alerting system** for the SSCP (Smart Card Clearing Platform) infrastructure at MTR. It uses Playwright for headless browser automation, DashScope (Qwen models) for AI-powered screenshot analysis, and DingTalk webhooks for alert delivery.

**What it monitors:**

| Dashboard | Purpose | Schedule |
|-----------|---------|----------|
| **SSCP Scheduled Job Monitoring** | Batch job status (failed, timeout, not-executed counts) | 06:00 daily |
| **SSCP Dashboard (CPP Payment)** | API endpoint health, CPP payment pipeline metrics (tapin/tapout, booking transactions, journey flow) | 06:00 daily |

Scheduling: **Python datetime-based** (no cron). `run_monitor_and_alert.py` sleeps until 06:00 daily, runs the cycle, repeats. Override with `SCHEDULE_HOUR` / `SCHEDULE_MINUTE` env vars.

**Kibana instance:** `https://kibana001.sscp.mtr.com.hk`

## Architecture

```
Kibana/
├── config.py                      # Single source of truth: URLs, creds, thresholds, browser settings
├── kibana_monitor.py              # Shared logic: login, capture, analyze, report, send (consolidated)
├── run_once.py                    # Single-run entry point (calls kibana_monitor.run_single_cycle)
├── run_monitor_and_alert.py       # Continuous daemon entry point (loops with hourly schedule)
├── kibana_token_manager.py        # Auth token management with auto-refresh (24h expiry)
├── ai_analysis.py                 # DashScope multimodal AI analysis of dashboard screenshots
├── prompt_manager.py              # AI prompt loading/formatting from markdown files in prompts/
├── dingtalk_sender.py             # DingTalk webhook message delivery (text + markdown)
├── prompts/                       # AI analysis prompt templates
│   ├── sscp_scheduled_job.md
│   ├── sscp_app_dashboard.md
│   └── detailed_dashboard_analysis_prompt.md
├── logs/                          # DingTalk message logs (ding_send_{HH}.txt)
├── media/                         # Screenshots + dashboard analysis text files
└── kibana_auth_tokens.json        # Auto-managed auth session (cookies, storage state)
```

### How It Works

1. **Login** -- Playwright opens headless Chromium, navigates to `/login.php`, fills credentials, clicks login, waits for `/api/security/v1/login` 204 response
2. **Token management** -- Session cookies saved to `kibana_auth_tokens.json`; tokens auto-refreshed every 24h or when server verification fails
3. **Dashboard capture** -- For each dashboard: navigate to Kibana URL, wait `networkidle` + configured render time (15s for job monitoring, 60s for CPP), take full-page screenshot, extract DOM metrics via `page.evaluate()`
4. **AI analysis** -- Screenshot sent to DashScope (`qwen3.5-flash`) with role-specific prompt (job monitoring vs app dashboard)
5. **Report merge** -- AI results preferred, DOM metrics used as fallback
6. **Alert delivery** -- Full detailed message saved to `logs/ding_send_{HH}.txt`; short format sent to DingTalk webhook: markdown with severity, metrics, abnormalities

### DingTalk Message Format

| Channel | Content |
|---------|---------|
| **DingTalk webhook** | Markdown report with emoji severity, key metrics, abnormalities, AI notes |
| **Log file** | Full markdown report appended to hourly `ding_send_{HH}.txt` |

### Alert Thresholds

| Metric | Warning | Critical |
|--------|---------|----------|
| Failed jobs | > 50 | -- |
| Timeout jobs | > 5 | -- |
| Not execute on time | > 0 | -- |
| Success count drop | > 1000 | -- |

Severity levels: `NORMAL` -> `WARNING` -> `CRITICAL` -> `SYSTEM_ERROR`

## Key Configuration

- **Credentials:** `KIBANA_USERNAME`, `KIBANA_PASSWORD` env vars (required)
- **DingTalk webhook:** `DINGTALK_WEBHOOK_URL` env var
- **DashScope API key:** `DASHSCOPE2_API_KEY` in `~/.bashrc` (loaded by `ai_analysis.py`)
- **AI model:** `qwen3.5-flash` via `https://dashscope-intl.aliyuncs.com/compatible-mode/v1`

## Running

### Single Run (recommended for testing)

```bash
cd /home/hermes/Kibana && python3 run_once.py
```

Exits after one complete monitoring cycle.

### Continuous Daemon

```bash
cd /home/hermes/Kibana && python3 run_monitor_and_alert.py
# Custom schedule time:
SCHEDULE_HOUR=8 SCHEDULE_MINUTE=30 python3 run_monitor_and_alert.py
# Or background:
nohup python3 run_monitor_and_alert.py > logs/daemon.log 2>&1 &
```

Runs in an infinite loop. Each iteration sleeps until the next scheduled time (default 06:00), runs one complete monitoring cycle, then repeats.

### Token Refresh Only

```bash
python3 kibana_token_manager.py
```

Standalone token refresh (useful for pre-warming sessions).

## Dependencies

```
playwright (chromium installed)
openai (Python SDK)
aiohttp
requests
```

Install:
```bash
pip install playwright openai aiohttp requests
playwright install chromium
```

## Development Notes

- **Refactored (May 2026):** Previously `run_monitor_and_alert.py` and `run_once.py` shared ~600 lines of duplicated code. Now all shared logic lives in `kibana_monitor.py` (login, capture, DOM extraction, AI analysis, report building, DingTalk delivery, media cleanup). Entry points are thin wrappers.
- **config.py** is the single source of truth for all constants -- URLs, credentials, thresholds, browser args, dashboard configs. All modules import from it.
- **dingtalk_sender.py** trimmed to two functions (`send_via_webhook`, `send_via_webhook_markdown`). Removed dead code.
- Login can still be flaky -- the Kibana auth page sometimes redirects back to `/login.php` after credential submission. Monitor logs for "MAY NEED MANUAL INTERVENTION" messages.
- Log filename format: `ding_send_{HH}.txt` (hourly rotation, no date component).
- Media files older than 1 day are auto-cleaned (run_once: after cycle; daemon: every 6 cycles).
