"""日本株スクリーニング エントリーポイント。

使い方:
  python main.py                 # 当日が営業日なら実行
  python main.py --force         # 休場日でも実行
  python main.py --codes 7203 6758   # 指定銘柄だけで試す
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import math
import shutil
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

from screener import conditions as cond
from screener.fetch import fetch_prices
from screener.market_calendar import is_trading_day
from screener.report import build_report, write_site
from screener.universe import select_universe

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "public"          # 公開用の出力先（gh-pagesブランチの中身）
WEB_ASSETS = ROOT / "web" / "assets"
JST = ZoneInfo("Asia/Tokyo")

log = logging.getLogger("screener")


def screen(universe: pd.DataFrame, prices: dict[str, pd.DataFrame], cfg: dict,
           as_of: dt.date) -> list[dict]:
    conds = cfg.get("conditions", [])
    sc = cfg.get("split_check", {})
    rows = []
    for _, u in universe.iterrows():
        df = prices.get(u["code"])
        if df is None or len(df) < 30:
            continue
        # 当日のデータが無い銘柄（売買停止・未更新）は対象外
        if df.index[-1].date() != as_of:
            continue
        try:
            if not cond.evaluate(df, conds):
                continue
        except Exception as e:  # noqa: BLE001
            log.warning("%s 判定エラー: %s", u["code"], e)
            continue
        m = cond.metrics(df)
        rows.append({
            "code": u["code"], "name": u["name"], "market": u["market"], "sector": u["sector"],
            **m,
            "split_warn": cond.split_suspect(df, sc.get("threshold_pct", 40), sc.get("lookback", 10)),
        })
    key = cfg.get("sort_by", "volume_ratio")
    rows.sort(key=lambda r: (-r[key] if r.get(key) is not None and not math.isnan(r[key]) else math.inf))
    return rows[: cfg.get("max_results", 100)]


def prune_archives(site: Path, keep: int) -> None:
    """古いアーカイブを削除（直近 keep 件だけ残す）。"""
    pages = sorted((site / "archive").glob("*.html"), reverse=True)
    for p in pages[keep:]:
        p.unlink()
        (site / "data" / f"{p.stem}.json").unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="休場日でも実行する")
    ap.add_argument("--codes", nargs="*", help="対象銘柄コードを上書き")
    ap.add_argument("--date", help="基準日 YYYY-MM-DD（省略時は今日 JST）")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    if args.codes:
        cfg.setdefault("universe", {})["codes"] = args.codes

    today = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(JST).date()
    if not args.force and not is_trading_day(today):
        log.info("%s は休場日のためスキップします", today)
        return 0

    universe = select_universe(cfg.get("universe", {}))
    data_cfg = cfg.get("data", {})
    prices = fetch_prices(universe["code"].tolist(), data_cfg.get("period", "2y"),
                          data_cfg.get("batch_size", 200))
    if not prices:
        log.error("株価を1件も取得できませんでした")
        return 1

    # 基準日 = 取得できたデータの最新日（当日分が未反映ならその前営業日）
    latest = max(df.index[-1].date() for df in prices.values())
    if latest != today:
        log.warning("最新データ日 %s が基準日 %s と異なります", latest, today)
    as_of = latest
    rows = screen(universe, prices, cfg, as_of)
    log.info("抽出: %d 銘柄", len(rows))

    date_str = as_of.isoformat()
    (SITE / "data").mkdir(parents=True, exist_ok=True)
    (SITE / "data" / f"{date_str}.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    archive_dates = sorted({p.stem for p in (SITE / "archive").glob("*.html")} | {date_str},
                           reverse=True)
    texts = [cond.describe(c) for c in cfg.get("conditions", [])]
    common = dict(date_str=date_str, rows=rows, prices=prices, condition_texts=texts,
                  universe_count=len(universe), fetched_count=len(prices), cfg=cfg,
                  archive_dates=archive_dates)
    write_site(SITE, date_str,
               build_report(**common, asset_prefix=""),
               build_report(**common, asset_prefix="../"))
    shutil.copytree(WEB_ASSETS, SITE / "assets", dirs_exist_ok=True)
    prune_archives(SITE, cfg.get("report", {}).get("keep_archives", 60))
    (ROOT / ".built").write_text(date_str)  # ワークフローが公開要否を判定するための目印
    log.info("レポート出力: %s", SITE / "index.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
