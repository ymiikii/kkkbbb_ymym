"""対象銘柄リストの取得（JPX 東証上場銘柄一覧）。"""
from __future__ import annotations

import io
import logging
import re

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


def load_jpx_list() -> pd.DataFrame:
    """JPXの上場銘柄一覧を取得し、code / name / market / sector の列で返す。"""
    url = _find_list_url()
    resp = requests.get(url, timeout=60, headers=HEADERS)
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
