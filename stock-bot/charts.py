"""PNG chart: price + moving averages + Bollinger, volume, RSI, MACD."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from analysis import add_indicators  # noqa: E402


def make_chart(ticker: str, raw: pd.DataFrame, days: int = 180) -> bytes:
    df = add_indicators(raw).iloc[-days:]
    fig, (ax1, ax2, ax3) = plt.subplots(
        3, 1, figsize=(10, 8), sharex=True, gridspec_kw={"height_ratios": [3, 1, 1]}
    )
    x = df.index

    ax1.fill_between(x, df["BB_low"], df["BB_high"], color="#9aa5b1", alpha=0.15, label="Bollinger")
    ax1.plot(x, df["Close"], color="#1f2933", lw=1.6, label="Close")
    ax1.plot(x, df["SMA20"], color="#2f80ed", lw=1, label="SMA20")
    ax1.plot(x, df["SMA50"], color="#f2994a", lw=1.2, label="SMA50")
    ax1.plot(x, df["SMA200"], color="#9b51e0", lw=1.2, label="SMA200")
    ax1.set_title(f"{ticker} – last {len(df)} trading days")
    ax1.legend(loc="upper left", fontsize=8, ncol=5)
    ax1.grid(alpha=0.25)

    vol = ax1.twinx()
    colors = ["#27ae60" if c >= o else "#eb5757" for c, o in zip(df["Close"], df["Open"])]
    vol.bar(x, df["Volume"], color=colors, alpha=0.2, width=1)
    vol.set_ylim(0, df["Volume"].max() * 4)
    vol.set_yticks([])

    ax2.plot(x, df["RSI"], color="#2f80ed", lw=1)
    ax2.axhline(70, color="#eb5757", ls="--", lw=0.8)
    ax2.axhline(30, color="#27ae60", ls="--", lw=0.8)
    ax2.set_ylim(0, 100)
    ax2.set_ylabel("RSI")
    ax2.grid(alpha=0.25)

    hist = df["MACD_hist"]
    ax3.bar(x, hist, color=["#27ae60" if h >= 0 else "#eb5757" for h in hist.fillna(0)], width=1, alpha=0.6)
    ax3.plot(x, df["MACD"], color="#1f2933", lw=1, label="MACD")
    ax3.plot(x, df["MACD_signal"], color="#f2994a", lw=1, label="Signal")
    ax3.set_ylabel("MACD")
    ax3.legend(loc="upper left", fontsize=8)
    ax3.grid(alpha=0.25)

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110)
    plt.close(fig)
    return buf.getvalue()
