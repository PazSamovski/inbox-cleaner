import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis import add_indicators, analyze, detect_signals, format_analysis, rsi  # noqa: E402
from charts import make_chart  # noqa: E402


def make_df(closes):
    closes = np.asarray(closes, dtype=float)
    idx = pd.bdate_range("2024-01-01", periods=len(closes))
    return pd.DataFrame({
        "Open": closes * 0.998, "High": closes * 1.01, "Low": closes * 0.99,
        "Close": closes, "Volume": np.full(len(closes), 1_000_000.0),
    }, index=idx)


def noisy(trend, n=300, seed=0):
    rng = np.random.default_rng(seed)
    return 100 * np.exp(np.cumsum(trend + rng.normal(0, 0.01, n)))


def test_uptrend_scores_positive():
    a = analyze("UP", make_df(noisy(0.003)))
    assert a.trend == "up"
    assert a.score > 0 and a.max_score == 6


def test_downtrend_scores_negative():
    a = analyze("DN", make_df(noisy(-0.003)))
    assert a.trend == "down"
    assert a.score < 0


def test_rsi_bounds_and_extremes():
    up = rsi(pd.Series(np.arange(1, 60, dtype=float)))
    assert up.dropna().iloc[-1] == 100
    r = rsi(pd.Series(noisy(0.0, 200)))
    assert r.dropna().between(0, 100).all()


def test_golden_cross_detected():
    # long decline then strong rally -> SMA50 crosses above SMA200
    closes = np.concatenate([np.linspace(200, 100, 250), np.linspace(100, 260, 150)])
    df = add_indicators(make_df(closes))
    found = False
    for end in range(220, len(df)):
        if any("Golden Cross" in s for s in detect_signals(df.iloc[: end + 1], lookback=1)):
            found = True
            break
    assert found


def test_volume_spike_signal():
    df = make_df(noisy(0.0, 100))
    df.iloc[-1, df.columns.get_loc("Volume")] = 5_000_000
    sigs = detect_signals(add_indicators(df), lookback=1)
    assert any("נפח" in s for s in sigs)


def test_short_history_still_works_without_sma200():
    a = analyze("NEW", make_df(noisy(0.002, 80)))
    assert a.max_score < 6
    assert any("200" in w for w in a.warnings)


def test_too_little_data_raises():
    with pytest.raises(ValueError):
        analyze("X", make_df(noisy(0, 10)))


def test_format_and_chart():
    df = make_df(noisy(0.001))
    text = format_analysis(analyze("AAPL", df))
    assert "AAPL" in text and "ציון" in text
    png = make_chart("AAPL", df)
    assert png[:4] == b"\x89PNG"
