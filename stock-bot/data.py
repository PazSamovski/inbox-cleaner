"""Market data via yfinance (Yahoo Finance). Tel Aviv stocks use the .TA suffix, e.g. TEVA.TA."""
from __future__ import annotations

import re

import pandas as pd
import yfinance as yf

TICKER_RE = re.compile(r"^[A-Za-z0-9.\-^=]{1,15}$")


def normalize_ticker(t: str) -> str | None:
    t = t.strip().upper()
    return t if TICKER_RE.match(t) else None


def fetch_history(ticker: str, period: str = "2y") -> pd.DataFrame:
    df = yf.Ticker(ticker).history(period=period, interval="1d", auto_adjust=True)
    if df is None or df.empty:
        raise LookupError(f"no data for {ticker}")
    df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df
