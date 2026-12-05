"""yfinance による株価取得。

auto_adjust=False で取得すると Open/High/Low/Close/Volume は
「株式分割のみ調整済み」の値になる（配当調整は Adj Close 列にのみ反映）。
本プログラムは分割のみ調整の値を使い、Adj Close は使わない。
"""
from __future__ import annotations

import logging
import time

import pandas as pd
import yfinance as yf

log = logging.getLogger(__name__)

COLUMNS = ["Open", "High", "Low", "Close", "Volume"]


def to_ticker(code: str) -> str:
    return f"{code}.T"


def fetch_prices(codes: list[str], period: str = "2y", batch_size: int = 200,
                 retries: int = 3) -> dict[str, pd.DataFrame]:
    """コード -> OHLCV DataFrame の dict を返す。取得できなかった銘柄は含まない。"""
    result: dict[str, pd.DataFrame] = {}
    for i in range(0, len(codes), batch_size):
        batch = codes[i:i + batch_size]
        tickers = [to_ticker(c) for c in batch]
        data = None
        for attempt in range(1, retries + 1):
            try:
                data = yf.download(
                    tickers, period=period, interval="1d",
                    auto_adjust=False, actions=False, group_by="ticker",
                    threads=True, progress=False,
                )
                break
            except Exception as e:  # noqa: BLE001
                log.warning("取得失敗 (%d/%d): %s", attempt, retries, e)
                time.sleep(5 * attempt)
        if data is None or data.empty:
            continue
        for code, t in zip(batch, tickers):
            try:
                df = data[t] if isinstance(data.columns, pd.MultiIndex) else data
            except KeyError:
                continue
            df = df[[c for c in COLUMNS if c in df.columns]].dropna(subset=["Close"])
            if len(df) > 0:
                df.index = pd.to_datetime(df.index).tz_localize(None)
                result[code] = df
        log.info("取得 %d/%d 銘柄", min(i + batch_size, len(codes)), len(codes))
        time.sleep(1)
    return result
