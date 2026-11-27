# 📈 Stock Trend Telegram Bot

A Telegram bot that analyzes stock trends with technical indicators (moving averages, RSI, MACD, Bollinger Bands), sends charts, keeps a watchlist and delivers a daily report with alerts.

> Technical information only, not investment advice.

## Setup (about 5 minutes)

### 1. Create the bot in Telegram
1. Open a chat with **@BotFather** in Telegram.
2. Send `/newbot`, choose a name and a username (must end with `bot`).
3. Copy the **token** you receive.

### 2. Install and run
```bash
cd stock-bot
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env           # then paste the token into .env
python bot.py
```

### 3. (Recommended) Lock the bot to yourself only
Send `/myid` to the bot, put the number in `ALLOWED_CHAT_IDS` in `.env`, and restart.

## Commands

| Command | What it does |
|---|---|
| `AAPL` (just the symbol) or `/a AAPL` | Trend analysis + chart |
| `/add AAPL MSFT TEVA.TA` | Add to watchlist |
| `/remove AAPL` | Remove from watchlist |
| `/list` | Show watchlist |
| `/report` | Trend summary for the whole watchlist + today's new signals |
| `/daily 23:30` / `/daily off` | Automatic daily report |
| `/myid` | Your chat ID |

Symbols: US stocks as-is (`AAPL`), Tel Aviv stocks with `.TA` (`TEVA.TA`, `LUMI.TA`), indices like `^GSPC`, `^TA125.TA`.

## How the trend score works

Six checks, each worth +1 (bullish) or −1 (bearish):

1. Price vs. SMA20 (short term)
2. Price vs. SMA50 (medium term)
3. Price vs. SMA200 (long term)
4. SMA50 vs. SMA200
5. MACD vs. its signal line
6. Slope of a linear regression over the last 20 days

Score ≥ +2 → 🟢 uptrend, ≤ −2 → 🔴 downtrend, otherwise 🟡 sideways.
RSI and Bollinger Bands appear as warnings (overbought/oversold) and do not affect the score.

**Alerts** in the daily report: Golden/Death Cross, crossing the SMA200, MACD crossover, RSI crossing 70/30, volume ≥ 2× average, 52-week high/low.

## Keeping it running 24/7
The bot only works while `python bot.py` is running. Options: a home computer that stays on, a Raspberry Pi, or a small cloud server (e.g. a free tier on Oracle Cloud / a cheap VPS) with `systemd` or `tmux`.

## Tests
```bash
pip install pytest
python -m pytest tests
```

## Files
- `analysis.py` – indicators, score, signals (no network, fully tested)
- `data.py` – data from Yahoo Finance via `yfinance`
- `charts.py` – chart image
- `storage.py` – watchlist and schedules (`data/store.json`)
- `bot.py` – the Telegram bot
