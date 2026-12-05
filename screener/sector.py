"""東証33業種のRS（業種内の中央値で算出）。"""
from __future__ import annotations

import datetime as dt

import pandas as pd

from screener import rs


def sector_rs(members: pd.DataFrame, prices: dict[str, pd.DataFrame], bench: pd.Series,
              scores: dict[str, float], stock_ratings: pd.Series, as_of: dt.date,
              base_days: int = 252, lags=(30, 60, 90), top_n: int = 5) -> list[dict]:
    """業種ごとに
    - RSライン = 構成銘柄のRSライン（株価÷TOPIX、252営業日前=100）の日々の中央値
    - RSスコア = 構成銘柄のRSスコアの中央値 → 33業種の中で1〜99に順位付け
    を求める。members は code / name / sector 列を持つ（時価総額で絞り込み済み）。
    """
    lines: dict[str, pd.Series] = {}
    for code in members["code"]:
        df = prices.get(code)
        if df is None or code not in stock_ratings.index or df.index[-1].date() != as_of:
            continue
        line = rs.rs_line(df["Close"], bench)
        if len(line) <= base_days or pd.isna(line.iloc[-1 - base_days]):
            continue
        lines[code] = line / line.iloc[-1 - base_days] * 100
    all_lines = pd.DataFrame(lines)

    out = []
    for sector, g in members[members["code"].isin(lines)].groupby("sector"):
        if not sector or sector == "-":
            continue
        codes = g["code"].tolist()
        med_line = all_lines[codes].median(axis=1, skipna=True).dropna()
        med_score = float(pd.Series([scores[c] for c in codes]).median())
        last_date = med_line.index[-1]

        def at(days: int) -> float | None:
            s = med_line[med_line.index <= last_date - pd.Timedelta(days=days)]
            return round(float(s.iloc[-1]), 1) if len(s) else None

        top = (g.assign(rating=g["code"].map(stock_ratings))
               .sort_values(["rating", "code"], ascending=[False, True]).head(top_n))
        out.append({
            "sector": sector,
            "count": len(codes),
            "score": med_score,
            "line_now": round(float(med_line.iloc[-1]), 1),
            **{f"line_{d}": at(d) for d in lags},
            "top": [{"code": r.code, "name": r.name, "rating": int(r.rating),
                     "market_cap": None if pd.isna(r.market_cap) else float(r.market_cap)}
                    for r in top.itertuples()],
        })
    if out:
        ratings = rs.rs_ratings(pd.Series({o["sector"]: o["score"] for o in out}))
        for o in out:
            o["rating"] = int(ratings[o["sector"]])
    out.sort(key=lambda o: (-o["rating"], -o["score"]))
    return out
