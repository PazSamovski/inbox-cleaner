"""Technical-analysis core: indicators, trend score and signals.

Pure pandas/numpy, no network access, so it can be unit-tested offline.
Input is a DataFrame with columns Open, High, Low, Close, Volume indexed by date.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


# ---------------------------------------------------------------- indicators

def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder's RSI."""
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    avg_loss = loss.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = avg_gain / avg_loss
    out = 100 - 100 / (1 + rs)
    # all gains, no losses -> RSI 100
    out = out.where(avg_loss != 0, 100.0)
    return out.where(avg_gain.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return line, sig, line - sig


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0):
    mid = sma(close, n)
    std = close.rolling(n, min_periods=n).std()
    return mid - k * std, mid, mid + k * std


def slope_pct(close: pd.Series, n: int = 20) -> float:
    """Linear-regression slope over the last n closes, as % of price per day."""
    tail = close.dropna().iloc[-n:]
    if len(tail) < n:
        return float("nan")
    x = np.arange(n)
    m = np.polyfit(x, tail.values, 1)[0]
    return float(m / tail.mean() * 100)


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    c = df["Close"]
    df["SMA20"] = sma(c, 20)
    df["SMA50"] = sma(c, 50)
    df["SMA200"] = sma(c, 200)
    df["RSI"] = rsi(c)
    df["MACD"], df["MACD_signal"], df["MACD_hist"] = macd(c)
    df["BB_low"], _, df["BB_high"] = bollinger(c)
    df["VolAvg20"] = sma(df["Volume"], 20)
    return df


# ---------------------------------------------------------------- analysis

@dataclass
class Analysis:
    ticker: str
    price: float
    change_1d: float
    change_1m: float
    change_ytd_like: float  # ~1 year (252 trading days) or as much as available
    rsi: float
    score: int
    max_score: int
    trend: str  # "up" | "down" | "sideways"
    reasons: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _pct(a: float, b: float) -> float:
    if b == 0 or np.isnan(a) or np.isnan(b):
        return float("nan")
    return (a / b - 1) * 100


def _crossed_above(a: pd.Series, b: pd.Series, lookback: int) -> bool:
    d = (a - b).dropna().iloc[-(lookback + 1):]
    if len(d) < 2:
        return False
    return bool(((d.shift(1) <= 0) & (d > 0)).iloc[1:].any())


def _crossed_below(a: pd.Series, b: pd.Series, lookback: int) -> bool:
    return _crossed_above(b, a, lookback)


def detect_signals(df: pd.DataFrame, lookback: int = 1) -> list[str]:
    """Events that happened in the last `lookback` bars. Used for alerts."""
    out = []
    if _crossed_above(df["SMA50"], df["SMA200"], lookback):
        out.append("✨ Golden Cross – ממוצע 50 חצה מעל ממוצע 200 (סימן חיובי לטווח ארוך)")
    if _crossed_below(df["SMA50"], df["SMA200"], lookback):
        out.append("☠️ Death Cross – ממוצע 50 חצה מתחת לממוצע 200 (סימן שלילי לטווח ארוך)")
    if _crossed_above(df["Close"], df["SMA200"], lookback):
        out.append("📈 המחיר פרץ מעל ממוצע 200")
    if _crossed_below(df["Close"], df["SMA200"], lookback):
        out.append("📉 המחיר ירד מתחת לממוצע 200")
    if _crossed_above(df["MACD"], df["MACD_signal"], lookback):
        out.append("🟢 MACD חצה מעל קו האות (מומנטום מתחזק)")
    if _crossed_below(df["MACD"], df["MACD_signal"], lookback):
        out.append("🔴 MACD חצה מתחת לקו האות (מומנטום נחלש)")
    seventy = pd.Series(70.0, index=df.index)
    thirty = pd.Series(30.0, index=df.index)
    if _crossed_above(df["RSI"], seventy, lookback):
        out.append("🔥 RSI עלה מעל 70 – קנייה-יתר")
    if _crossed_below(df["RSI"], thirty, lookback):
        out.append("🧊 RSI ירד מתחת ל-30 – מכירה-יתר")

    last = df.iloc[-lookback:]
    if (last["Volume"] > 2 * last["VolAvg20"]).any():
        out.append("📊 נפח מסחר חריג (פי 2+ מהממוצע)")
    if len(df) >= 252:
        prev_high = df["High"].iloc[-252:-lookback].max()
        if (last["Close"] > prev_high).any():
            out.append("🚀 שיא של 52 שבועות")
        prev_low = df["Low"].iloc[-252:-lookback].min()
        if (last["Close"] < prev_low).any():
            out.append("⚠️ שפל של 52 שבועות")
    return out


def analyze(ticker: str, raw: pd.DataFrame) -> Analysis:
    if raw is None or len(raw) < 30:
        raise ValueError("not enough data")
    df = add_indicators(raw)
    last = df.iloc[-1]
    c = df["Close"]
    price = float(last["Close"])

    score = 0
    max_score = 0
    reasons: list[str] = []

    def vote(cond_up: bool | None, up_txt: str, down_txt: str):
        nonlocal score, max_score
        if cond_up is None:
            return
        max_score += 1
        if cond_up:
            score += 1
            reasons.append("✅ " + up_txt)
        else:
            score -= 1
            reasons.append("❌ " + down_txt)

    def known(*vals) -> bool:
        return all(not pd.isna(v) for v in vals)

    s20, s50, s200 = last["SMA20"], last["SMA50"], last["SMA200"]
    vote(price > s20 if known(s20) else None, "מחיר מעל ממוצע 20 (טווח קצר)", "מחיר מתחת לממוצע 20 (טווח קצר)")
    vote(price > s50 if known(s50) else None, "מחיר מעל ממוצע 50 (טווח בינוני)", "מחיר מתחת לממוצע 50 (טווח בינוני)")
    vote(price > s200 if known(s200) else None, "מחיר מעל ממוצע 200 (טווח ארוך)", "מחיר מתחת לממוצע 200 (טווח ארוך)")
    vote(s50 > s200 if known(s50, s200) else None, "ממוצע 50 מעל ממוצע 200", "ממוצע 50 מתחת לממוצע 200")
    vote(last["MACD"] > last["MACD_signal"] if known(last["MACD"], last["MACD_signal"]) else None,
         "MACD מעל קו האות (מומנטום חיובי)", "MACD מתחת לקו האות (מומנטום שלילי)")
    sl = slope_pct(c, 20)
    vote(sl > 0 if known(sl) else None, f"שיפוע 20 יום חיובי ({sl:+.2f}% ליום)", f"שיפוע 20 יום שלילי ({sl:+.2f}% ליום)")

    warnings = []
    r = float(last["RSI"]) if known(last["RSI"]) else float("nan")
    if r >= 70:
        warnings.append(f"RSI {r:.0f} – קנייה-יתר, ייתכן תיקון")
    elif r <= 30:
        warnings.append(f"RSI {r:.0f} – מכירה-יתר, ייתכן ריבאונד")
    if known(last["BB_high"]) and price > last["BB_high"]:
        warnings.append("המחיר מעל רצועת בולינגר העליונה")
    elif known(last["BB_low"]) and price < last["BB_low"]:
        warnings.append("המחיר מתחת לרצועת בולינגר התחתונה")
    if not known(s200):
        warnings.append("אין מספיק היסטוריה לממוצע 200")

    ratio = score / max_score if max_score else 0
    trend = "up" if ratio >= 0.34 else "down" if ratio <= -0.34 else "sideways"

    n = len(c)
    return Analysis(
        ticker=ticker,
        price=price,
        change_1d=_pct(price, float(c.iloc[-2])) if n >= 2 else float("nan"),
        change_1m=_pct(price, float(c.iloc[-22])) if n >= 22 else float("nan"),
        change_ytd_like=_pct(price, float(c.iloc[-min(n, 253)])),
        rsi=r,
        score=score,
        max_score=max_score,
        trend=trend,
        reasons=reasons,
        signals=detect_signals(df, lookback=5),
        warnings=warnings,
    )


# ---------------------------------------------------------------- formatting

TREND_LABEL = {"up": "🟢 מגמת עלייה", "down": "🔴 מגמת ירידה", "sideways": "🟡 דשדוש / ללא מגמה ברורה"}


def _fmt_pct(x: float) -> str:
    return "—" if pd.isna(x) else f"{x:+.2f}%"


def format_analysis(a: Analysis) -> str:
    lines = [
        f"<b>{a.ticker}</b>  {a.price:,.2f}",
        f"יום: {_fmt_pct(a.change_1d)} | חודש: {_fmt_pct(a.change_1m)} | שנה: {_fmt_pct(a.change_ytd_like)}",
        "",
        f"<b>{TREND_LABEL[a.trend]}</b>  (ציון {a.score:+d} מתוך ±{a.max_score})",
        "",
        *a.reasons,
    ]
    if not pd.isna(a.rsi):
        lines.append(f"RSI: {a.rsi:.0f}")
    if a.warnings:
        lines += ["", "<b>שים לב:</b>", *("• " + w for w in a.warnings)]
    if a.signals:
        lines += ["", "<b>אותות מהשבוע האחרון:</b>", *a.signals]
    return "\n".join(lines)


def format_summary_row(a: Analysis) -> str:
    icon = {"up": "🟢", "down": "🔴", "sideways": "🟡"}[a.trend]
    return f"{icon} <b>{a.ticker}</b> {a.price:,.2f} ({_fmt_pct(a.change_1d)}) ציון {a.score:+d}"
