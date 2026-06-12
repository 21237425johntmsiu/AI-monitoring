# SSCP Schedule Jobs Monitor

Monitors scheduled batch jobs in the MTR Station Service Cloud Platform (SSCP) and sends DingTalk alerts.

## Prerequisites

- Python 3.12+
- Playwright (Chromium installed)
- Environment variables:
  - `SSCP_USERNAME` — SSCP login username
  - `SSCP_PASSWORD` — SSCP login password
  - `DINGTALK_WEBHOOK_URL` — DingTalk bot webhook URL
  - `DASHSCOPE2_API_KEY` — For CAPTCHA solving (via Qwen model)

## Setup

```bash
# Install Playwright and Chromium
pip install playwright
playwright install chromium

# Set environment variables (see /root/.hermes/.env)
export SSCP_USERNAME="your_username"
export SSCP_PASSWORD="your_password"
export DINGTALK_WEBHOOK_URL="https://oapi.dingtalk.com/robot/send?access_token=xxx"
```

## Usage

```bash
cd /home/hermes/sscp
python3 run_jobs_check.py
```

## Architecture

- **config.py** — Centralized configuration (URLs, browser settings, credentials via env vars)
- **sscp_auth_manager.py** — Handles login with CAPTCHA solving (DashScope AI) and session cookie/storage management
- **run_jobs_check.py** — Main monitor: logs in, checks each job via Playwright browser automation, builds report
- **dingtalk_sender.py** — Sends DingTalk webhook messages and saves logs
- **prompt_manager.py** — AI analysis prompt management
- **ai_analysis.py** — AI-powered analysis of job status data

## Jobs Monitored

| # | Job Name | Description |
|---|----------|-------------|
| 1 | mepArDailyUpload | AFC日终文件上送 |
| 2 | brDailyFix | 日终定时任务(系统补录等) |
| 3 | compensateClean | transaction日终容量清理 |
| 4 | channelCover | 支付渠道覆盖 |
| 5 | channelRelease | 支付渠道解约 |
| 6 | eodParam | payment获取eod参数定时调度 |
| 7 | report (microservice) | schedule 所有报表的任务 (10 sub-jobs) |

## Output

- **logs/sscp_jobs_*.txt** — Full job check report with timestamps
- **logs/ding_send_*.txt** — DingTalk messages sent
- **media/sscp_jobs_*.png** — Screenshots of each job check

## Cron Schedule

Runs daily at 06:00 via Hermes cronjob `sscp_jobs_monitor.sh`:
```
0 6 * * * → /root/.hermes/scripts/sscp_jobs_monitor.sh
```
