"""東証の営業日判定。"""
from __future__ import annotations

import datetime as dt

import jpholiday


def is_trading_day(day: dt.date) -> bool:
    """土日・祝日・年末年始（12/31〜1/3）を休場とみなす。"""
    if day.weekday() >= 5:
        return False
    if jpholiday.is_holiday(day):
        return False
    if (day.month == 12 and day.day == 31) or (day.month == 1 and day.day <= 3):
        return False
    return True
