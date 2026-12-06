"""対象銘柄リストの取得（JPX 東証上場銘柄一覧）。"""
from __future__ import annotations

import datetime as dt
import io
import logging
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import pandas as pd
import requests

log = logging.getLogger(__name__)

JPX_BASE = "https://www.jpx.co.jp"
JPX_PAGE = JPX_BASE + "/markets/statistics-equities/misc/01.html"
HEADERS = {"User-Agent": "Mozilla/5.0"}


def _find_list_url() -> str:
    """一覧ページから data_j.xls(x) へのリンクを探す（ファイル名・拡張子の変更に対応）。"""
    page = requests.get(JPX_PAGE, timeout=60, headers=HEADERS)
    page.raise_for_status()
    m = re.search(r'href="([^"]*data_j\.xlsx?)"', page.text)
    if not m:
        raise RuntimeError("JPXの上場銘柄一覧ファイルのリンクが見つかりません")
    href = m.group(1)
    return href if href.startswith("http") else JPX_BASE + href


@lru_cache(maxsize=1)
def load_jpx_list() -> pd.DataFrame:
    """JPXの上場銘柄一覧を取得し、code / name / market / sector の列で返す。"""
    url = _find_list_url()
    resp = requests.get(url, timeout=60, headers=HEADERS)
    resp.raise_for_status()
    df = pd.read_excel(io.BytesIO(resp.content), dtype={"コード": str})
    return pd.DataFrame(
        {
            "code": df["コード"].astype(str).str.strip(),
            # 全角英数字を半角に（ＨＥＮＮＧＥ → HENNGE）
            "name": df["銘柄名"].astype(str).map(lambda x: unicodedata.normalize("NFKC", x).strip()),
            "market": df["市場・商品区分"].astype(str).str.strip(),
            "sector": df["33業種区分"].astype(str).str.strip(),
        }
    )


def fetch_market_caps(min_cap: float) -> pd.DataFrame:
    """Yahoo Finance のスクリーナーで時価総額 min_cap 以上の日本株を取得（code, market_cap）。"""
    import yfinance as yf
    from yfinance import EquityQuery as Q

    q = Q("and", [Q("eq", ["region", "jp"]), Q("gt", ["intradaymarketcap", min_cap])])
    rows, offset, total = [], 0, None
    while total is None or offset < total:
        r = yf.screen(q, size=250, offset=offset, sortField="intradaymarketcap", sortAsc=False)
        quotes = r.get("quotes", [])
        total = r.get("total", 0)
        if not quotes:
            break
        for x in quotes:
            sym = x.get("symbol", "")
            if sym.endswith(".T") and x.get("marketCap"):
                rows.append({"code": sym[:-2], "market_cap": float(x["marketCap"])})
        offset += len(quotes)
    log.info("時価総額リスト取得: %d 件（Yahoo総数 %s）", len(rows), total)
    if not rows:
        raise RuntimeError("時価総額リストを取得できませんでした")
    return pd.DataFrame(rows).drop_duplicates("code")


def load_market_caps(cache: Path, min_cap: float, refresh_days: int) -> pd.DataFrame:
    """キャッシュが新しければそれを使い、古ければ取り直す（失敗時は古いキャッシュで続行）。"""
    if cache.exists():
        age = (dt.datetime.now() - dt.datetime.fromtimestamp(cache.stat().st_mtime)).days
        cached = pd.read_csv(cache, dtype={"code": str})
        meta_ok = "min_cap" in cached.columns and float(cached["min_cap"].iloc[0]) == float(min_cap)
        if age < refresh_days and meta_ok:
            log.info("時価総額リスト: キャッシュ使用（%d日前）", age)
            return cached
    else:
        cached = None
    try:
        df = fetch_market_caps(min_cap)
    except Exception as e:  # noqa: BLE001
        if cached is not None:
            log.warning("時価総額の取得に失敗。古いキャッシュを使用します: %s", e)
            return cached
        raise
    df["min_cap"] = min_cap
    cache.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(cache, index=False)
    return df


def select_universe(cfg: dict, cache: Path) -> pd.DataFrame:
    df = load_jpx_list()
    markets = cfg.get("markets") or ["プライム"]
    mask = df["market"].apply(lambda m: any(k in m for k in markets))
    mask &= df["market"].str.contains("内国株式")   # ETF/REIT等を除外
    df = df[mask]
    codes = [str(c) for c in (cfg.get("codes") or [])]
    if codes:
        out = df[df["code"].isin(codes)].assign(market_cap=float("nan"))
    else:
        min_cap = float(cfg.get("min_market_cap", 5e10))
        caps = load_market_caps(cache, min_cap, int(cfg.get("market_cap_refresh_days", 7)))
        out = df.merge(caps[["code", "market_cap"]], on="code", how="inner")
        out = out[out["market_cap"] >= min_cap]
    log.info("対象銘柄: %d 件", len(out))
    return out.reset_index(drop=True)


def select_listed(cfg: dict) -> pd.DataFrame:
    """市場区分だけで選ぶ（時価総額の制約なし）。"""
    df = load_jpx_list()
    markets = cfg.get("markets") or ["プライム"]
    mask = df["market"].apply(lambda m: any(k in m for k in markets))
    mask &= df["market"].str.contains("内国株式")
    out = df[mask]
    codes = [str(c) for c in (cfg.get("codes") or [])]
    if codes:
        out = out[out["code"].isin(codes)]
    return out.reset_index(drop=True)
