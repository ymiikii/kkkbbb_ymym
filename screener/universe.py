"""対象銘柄リストの取得（JPX 東証上場銘柄一覧）。"""
from __future__ import annotations

import io
import logging

import pandas as pd
import requests

log = logging.getLogger(__name__)

JPX_LIST_URL = (
    "https://www.jpx.co.jp/markets/statistics-equities/misc/"
    "tvdivq0000001vg2-att/data_j.xls"
)


def load_jpx_list() -> pd.DataFrame:
    """JPXの上場銘柄一覧を取得し、code / name / market / sector の列で返す。"""
    resp = requests.get(JPX_LIST_URL, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
    resp.raise_for_status()
    df = pd.read_excel(io.BytesIO(resp.content), dtype={"コード": str})
    return pd.DataFrame(
        {
            "code": df["コード"].astype(str).str.strip(),
            "name": df["銘柄名"].astype(str).str.strip(),
            "market": df["市場・商品区分"].astype(str).str.strip(),
            "sector": df["33業種区分"].astype(str).str.strip(),
        }
    )


def select_universe(cfg: dict) -> pd.DataFrame:
    df = load_jpx_list()
    codes = [str(c) for c in (cfg.get("codes") or [])]
    if codes:
        out = df[df["code"].isin(codes)]
    else:
        markets = cfg.get("markets") or ["プライム"]
        mask = df["market"].apply(lambda m: any(k in m for k in markets))
        # 内国株式のみ（ETF/REIT等を除外）
        mask &= df["market"].str.contains("内国株式")
        out = df[mask]
    log.info("対象銘柄: %d 件", len(out))
    return out.reset_index(drop=True)
