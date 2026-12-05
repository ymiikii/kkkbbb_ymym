"""テクニカル指標とスクリーニング条件。"""
from __future__ import annotations

from typing import Callable

import pandas as pd


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = gain / loss
    return 100 - 100 / (1 + rs)


def _min_price(df, c):
    return df["Close"].iloc[-1] >= c["value"]


def _min_turnover(df, c):
    days = c.get("days", 20)
    tv = (df["Close"] * df["Volume"]).tail(days).mean()
    return tv >= c["value"]


def _above_ma(df, c):
    p = c["period"]
    if len(df) < p:
        return False
    return df["Close"].iloc[-1] > df["Close"].rolling(p).mean().iloc[-1]


def _ma_cross(df, c):
    s, l, within = c.get("short", 25), c.get("long", 75), c.get("within", 3)
    if len(df) < l + within + 1:
        return False
    ms = df["Close"].rolling(s).mean()
    ml = df["Close"].rolling(l).mean()
    above = ms > ml
    crossed = above & ~above.shift(1, fill_value=True)
    return bool(crossed.tail(within).any()) and bool(above.iloc[-1])


def _volume_spike(df, c):
    days = c.get("days", 20)
    if len(df) < days + 1:
        return False
    avg = df["Volume"].iloc[-days - 1:-1].mean()
    return avg > 0 and df["Volume"].iloc[-1] / avg >= c.get("ratio", 2.0)


def _rsi_range(df, c):
    v = rsi(df["Close"], c.get("period", 14)).iloc[-1]
    return pd.notna(v) and c.get("min", 0) <= v <= c.get("max", 100)


def _new_high(df, c):
    days = c.get("days", 250)
    if len(df) < days:
        return False
    return df["Close"].iloc[-1] >= df["High"].tail(days).max()


CONDITIONS: dict[str, Callable[[pd.DataFrame, dict], bool]] = {
    "min_price": _min_price,
    "min_turnover": _min_turnover,
    "above_ma": _above_ma,
    "ma_cross": _ma_cross,
    "volume_spike": _volume_spike,
    "rsi_range": _rsi_range,
    "new_high": _new_high,
}


def describe(c: dict) -> str:
    t = c["type"]
    if t == "min_price":
        return f"株価 {c['value']:,}円以上"
    if t == "min_turnover":
        return f"{c.get('days', 20)}日平均売買代金 {c['value'] / 1e8:g}億円以上"
    if t == "above_ma":
        return f"終値 > {c['period']}日移動平均"
    if t == "ma_cross":
        return f"{c.get('short', 25)}日線が{c.get('long', 75)}日線を{c.get('within', 3)}日以内に上抜け"
    if t == "volume_spike":
        return f"出来高が{c.get('days', 20)}日平均の{c.get('ratio', 2.0)}倍以上"
    if t == "rsi_range":
        return f"RSI({c.get('period', 14)}) {c.get('min', 0)}〜{c.get('max', 100)}"
    if t == "new_high":
        return f"{c.get('days', 250)}日高値更新"
    return t


def evaluate(df: pd.DataFrame, conditions: list[dict]) -> bool:
    for c in conditions:
        fn = CONDITIONS.get(c["type"])
        if fn is None:
            raise ValueError(f"未知の条件タイプ: {c['type']}")
        if not fn(df, c):
            return False
    return True


def metrics(df: pd.DataFrame) -> dict:
    close = df["Close"]
    prev = close.iloc[-2] if len(close) > 1 else close.iloc[-1]
    vol_avg = df["Volume"].iloc[-21:-1].mean() if len(df) > 21 else float("nan")
    return {
        "close": float(close.iloc[-1]),
        "change_pct": float((close.iloc[-1] / prev - 1) * 100) if prev else 0.0,
        "volume": int(df["Volume"].iloc[-1]),
        "volume_ratio": float(df["Volume"].iloc[-1] / vol_avg) if vol_avg and vol_avg > 0 else float("nan"),
        "turnover": float((close * df["Volume"]).tail(20).mean()),
        "rsi": float(rsi(close).iloc[-1]),
    }


def split_suspect(df: pd.DataFrame, threshold_pct: float = 40, lookback: int = 10) -> bool:
    """分割未反映の疑い: 直近で1日の変動率が閾値を超えた。"""
    ret = df["Close"].pct_change().tail(lookback).abs() * 100
    return bool((ret > threshold_pct).any())
