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
import shutil
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

from screener import rs, vcp
from screener.trend import trend_template
from screener.fundamentals import op_income_yoy
from screener.fetch import fetch_prices
from screener.market_calendar import is_trading_day
from screener.report import build_report, write_site
from screener.surge import turnover_surge
from screener.universe import load_market_caps, select_listed, select_universe

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "public"          # 公開用の出力先（gh-pagesブランチの中身）
WEB_ASSETS = ROOT / "web" / "assets"
JST = ZoneInfo("Asia/Tokyo")

log = logging.getLogger("screener")


def screen(universe: pd.DataFrame, prices: dict[str, pd.DataFrame], bench: pd.Series,
           cfg: dict, as_of: dt.date) -> tuple[list[dict], dict[str, pd.Series], int]:
    """1. RSレーティング ≥ 下限 → 2. RSラインが52週高値更新 の順に絞り込む。

    戻り値: (抽出銘柄, 抽出銘柄のRSライン, RSレーティングを計算できた銘柄数)
    """
    sc = cfg.get("screening", {})
    weights = {int(k): float(v) for k, v in (sc.get("rs_weights") or
               {63: 0.4, 126: 0.2, 189: 0.2, 252: 0.2}).items()}
    split_cfg = cfg.get("split_check", {})
    base_days = cfg.get("report", {}).get("rs_base_days", 252)

    # 当日データがある銘柄だけでRSスコアを計算し、ユニバース内で順位付け
    scores = {}
    for code in universe["code"]:
        df = prices.get(code)
        if df is None or df.index[-1].date() != as_of:
            continue
        scores[code] = rs.rs_score(df["Close"], weights)
    ratings = rs.rs_ratings(pd.Series(scores, dtype=float))
    log.info("RSレーティング算出: %d 銘柄（データ不足 %d）", len(ratings), len(scores) - len(ratings))

    info = universe.set_index("code")
    vcp_cfg = cfg.get("vcp") or {}
    vcp_min = float(vcp_cfg.get("min_score", 0.8))

    def base_row(code: str, rating: int, df: pd.DataFrame) -> dict:
        u = info.loc[code]
        close = df["Close"]
        return {
            "code": code, "name": u["name"], "market": u["market"], "sector": u["sector"],
            "market_cap": None if pd.isna(u["market_cap"]) else float(u["market_cap"]),
            "rs_rating": int(rating),
            "rs_score": round(float(scores[code]) * 100, 2),
            "volume_ratio": rs.volume_ratio(df["Volume"], sc.get("volume_avg_days", 50)),
            "close": float(close.iloc[-1]),
            "change_pct": float((close.iloc[-1] / close.iloc[-2] - 1) * 100) if len(close) > 1 else 0.0,
            "split_warn": rs.split_suspect(close, split_cfg.get("threshold_pct", 40),
                                           split_cfg.get("lookback", 10)),
        }

    rows, vcp_rows, lines = [], [], {}
    stage1 = stage2 = 0
    vcp_scores = []
    for code, rating in ratings.items():
        # 1. RSレーティング
        if rating < sc.get("rs_rating_min", 70):
            continue
        stage1 += 1
        df = prices[code]
        # 2. トレンドテンプレート
        if not trend_template(df, sc.get("trend_template")):
            continue
        stage2 += 1
        line = rs.rs_line(df["Close"], bench)

        # 3a. RSラインの52週高値更新
        if rs.rs_line_new_high(line, sc.get("rs_line_high_days", 252)):
            since, capped = rs.days_since_prev_high(line, sc.get("rs_line_high_days", 252))
            rows.append({**base_row(code, rating, df),
                         "rs_high_days": since, "rs_high_days_capped": capped})
            lines[code] = rs.normalize(line, base_days)
        else:
            # 3a'. ブレイク直前: RSラインが52週高値の N% 以内、かつブレイクすれば M 日以上ぶり
            gap = rs.gap_to_high(line, sc.get("rs_line_high_days", 252))
            if gap is not None and gap <= float(sc.get("rs_line_near_pct", 3.0)):
                since, capped = rs.days_since_prev_high(line, sc.get("rs_line_high_days", 252))
                if since is not None and since >= int(sc.get("rs_line_near_min_days", 20)):
                    rows.append({**base_row(code, rating, df), "rs_near": True,
                                 "rs_gap_pct": round(-gap, 2), "rs_high_days": None,
                                 "rs_near_days": since, "rs_near_days_capped": capped})
                    lines[code] = rs.normalize(line, base_days)

        # 3b. ボラティリティ収縮（VCP）スコア
        v = vcp.analyze(df, vcp_cfg)
        vcp_scores.append(v.score)
        if v.score >= vcp_min:
            dates = df.index
            vcp_rows.append({
                **base_row(code, rating, df),
                "vcp_score": v.score,
                "vcp_status": v.status,
                "vcp_pivot": v.pivot,
                "vcp_parts": v.parts,
                "vcp_contractions": [
                    {"from": dates[h].strftime("%Y-%m-%d"), "to": dates[l].strftime("%Y-%m-%d"),
                     "depth": round(d, 1)} for h, l, d in v.contractions],
                "vcp_swings": [{"t": dates[w.idx].strftime("%Y-%m-%d"), "p": round(w.price, 2),
                                "k": w.kind} for w in v.swings],
            })
            lines[code] = rs.normalize(line, base_days)

    log.info("1. RS≥%s: %d 銘柄 → 2. トレンドテンプレート: %d 銘柄 → 3a. RSライン52週高値: %d 銘柄 / "
             "3b. VCPスコア≥%.2f: %d 銘柄", sc.get("rs_rating_min", 70), stage1, stage2, len(rows),
             vcp_min, len(vcp_rows))
    if vcp_scores:
        q = pd.Series(vcp_scores).quantile([0.5, 0.9, 1.0]).round(2).tolist()
        log.info("VCPスコア分布（トレンドテンプレート通過銘柄）: 中央値 %s / 上位10%% %s / 最高 %s", *q)

    # RSライン: 高値更新が何日ぶりか（大きい順）→ RSレーティング
    # その後ろにブレイク直前（高値に近い順）
    rows.sort(key=lambda r: (1, -r["rs_gap_pct"], -r["rs_rating"]) if r.get("rs_near")
              else (0, -(r["rs_high_days"] or 0), -r["rs_rating"]))
    rows = rows[: cfg.get("max_results", 200)]
    # VCP: ブレイク → 上抜け(出来高不足) → ピボット中、同じ状態の中はスコア順
    order = {"ブレイク": 0, "上抜け(出来高不足)": 1, "ピボット中": 2}
    vcp_rows.sort(key=lambda r: (order.get(r["vcp_status"], 9), -r["vcp_score"], -r["rs_rating"]))
    vcp_rows = vcp_rows[: cfg.get("max_results", 200)]
    # RSラインとVCPの両方に該当 → RSラインの方にだけ載せ（赤字）、VCPの値はRSラインの行に持たせる
    vcp_by = {r["code"]: r for r in vcp_rows}
    for r in rows:
        v = vcp_by.get(r["code"])
        if v:
            r.update({k: val for k, val in v.items() if k.startswith("vcp_")})
            r["both"] = True
    vcp_rows = [r for r in vcp_rows if r["code"] not in {x["code"] for x in rows}]
    log.info("RSライン・VCP両方に該当: %d 銘柄（RSライン側に表示）", sum(1 for r in rows if r.get("both")))

    fin = {}
    for r in rows + vcp_rows:
        if r["code"] not in fin:
            fin[r["code"]] = op_income_yoy(r["code"])
        f = fin[r["code"]]
        r["op_yoy"], r["op_yoy_label"], r["op_period"] = f["yoy"], f["label"], f["period"]
    # 高RS: ユニバース（時価総額500億円以上）でRSレーティングが下限以上（条件はRSのみ）
    hi_min = int(cfg.get("high_rs", {}).get("min_rating", 95))
    high_rs = [{"code": c, "name": info.loc[c, "name"], "rs_rating": int(r),
                "market_cap": None if pd.isna(info.loc[c, "market_cap"]) else float(info.loc[c, "market_cap"])}
               for c, r in ratings.items() if r >= hi_min]
    high_rs.sort(key=lambda x: (-x["rs_rating"], -(x["market_cap"] or 0)))
    log.info("高RS（RS≥%d）: %d 銘柄", hi_min, len(high_rs))
    for r in high_rs:
        if r["code"] not in fin:
            fin[r["code"]] = op_income_yoy(r["code"])
        f = fin[r["code"]]
        r["op_yoy"], r["op_yoy_label"], r["op_period"] = f["yoy"], f["label"], f["period"]
    return rows, vcp_rows, lines, len(ratings), high_rs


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

    universe = select_universe(cfg.get("universe", {}), SITE / "cache" / "market_cap.csv")
    data_cfg = cfg.get("data", {})
    bench_code = str(data_cfg.get("benchmark", "1306"))
    prices = fetch_prices(universe["code"].tolist() + [bench_code], data_cfg.get("period", "2y"),
                          data_cfg.get("batch_size", 200))
    bench_df = prices.pop(bench_code, None)
    # 出来高急増ランキング用: 時価総額 surge.min_market_cap 以上の全銘柄（追加分はチャート用の1年分だけ取得）
    scfg = cfg.get("surge", {})
    listed = select_listed(cfg.get("universe", {}))
    # 時価総額（全銘柄分。おおよそで良いので universe と同じ間隔で更新）
    cap_map = {}
    try:
        caps_all = load_market_caps(SITE / "cache" / "market_cap_all.csv", 0,
                                    int(cfg.get("universe", {}).get("market_cap_refresh_days", 7)))
        cap_map = caps_all.set_index("code")["market_cap"].to_dict()
    except Exception as e:  # noqa: BLE001
        log.warning("全銘柄の時価総額を取得できませんでした（出来高急増は時価総額で絞らずに実行）: %s", e)
    surge_min_cap = float(scfg.get("min_market_cap", 0))
    if cap_map and surge_min_cap > 0:
        listed = listed[listed["code"].map(lambda c: (cap_map.get(c) or 0) >= surge_min_cap)]
    extra = [c for c in listed["code"] if c not in prices]
    log.info("出来高急増の対象: %d 銘柄（追加取得 %d）", len(listed), len(extra))
    prices.update(fetch_prices(extra, scfg.get("period", "1y"), data_cfg.get("batch_size", 200)))
    if bench_df is None or not prices:
        log.error("株価（またはベンチマーク %s）を取得できませんでした", bench_code)
        return 1

    # 基準日 = 取得できたデータの最新日（当日分が未反映ならその前営業日）
    latest = max(df.index[-1].date() for df in prices.values())
    if latest != today:
        log.warning("最新データ日 %s が基準日 %s と異なります", latest, today)
    as_of = latest
    rows, vcp_rows, lines, rated, high_rs = screen(universe, prices, bench_df["Close"], cfg, as_of)
    log.info("抽出: RSライン %d 銘柄 / VCP %d 銘柄", len(rows), len(vcp_rows))
    surge_rows = turnover_surge(listed, prices, as_of,
                                min_turnover=float(scfg.get("min_turnover", 5e8)),
                                avg_days=int(scfg.get("avg_days", 100)), top_n=int(scfg.get("top_n", 20)))
    for r in surge_rows:
        if r["code"] not in lines:
            lines[r["code"]] = rs.normalize(rs.rs_line(prices[r["code"]]["Close"], bench_df["Close"]),
                                            cfg.get("report", {}).get("rs_base_days", 252))
    for r in surge_rows:
        r["market_cap"] = cap_map.get(r["code"])
    log.info("出来高急増: %d 銘柄", len(surge_rows))

    date_str = as_of.isoformat()
    (SITE / "data").mkdir(parents=True, exist_ok=True)
    (SITE / "data" / f"{date_str}.json").write_text(
        json.dumps({"rs_line": rows, "vcp": vcp_rows, "surge": surge_rows, "high_rs": high_rs}, ensure_ascii=False, indent=1), encoding="utf-8")

    archive_dates = sorted({p.stem for p in (SITE / "archive").glob("*.html")} | {date_str},
                           reverse=True)
    ucfg, sc = cfg.get("universe", {}), cfg.get("screening", {})
    tt = sc.get("trend_template") or {}
    vc = cfg.get("vcp") or {}
    texts = [
        f"ユニバース: {'・'.join(ucfg.get('markets', []))}（内国株式）、"
        f"時価総額 {ucfg.get('min_market_cap', 5e10) / 1e8:,.0f}億円以上（{ucfg.get('market_cap_refresh_days', 7)}日ごとに更新）",
        f"1. RSレーティング {sc.get('rs_rating_min', 70)} 以上"
        "（0.4×3か月＋0.2×6か月＋0.2×9か月＋0.2×12か月 騰落率をユニバース内で1〜99に順位付け）",
        f"2. トレンドテンプレート: 終値＞50日線＞100日線＞200日線、200日線が{tt.get('ma200_up_days', 21)}営業日前より上（1か月以上上向き）、"
        f"52週安値から+{tt.get('above_52w_low_pct', 30)}%以上、52週高値から−{tt.get('within_52w_high_pct', 25)}%以内",
        f"3. RSライン（株価÷TOPIX）が {sc.get('rs_line_high_days', 252)} 営業日高値を更新",
        f"TOPIXは連動ETF（{bench_code}）で代用。出来高比 = 当日出来高 ÷ 直近{sc.get('volume_avg_days', 50)}日平均（当日除く）",
        "RS高値日ぶり = 前回RSラインが52週高値を更新した日から何営業日ぶりの更新か（「+」はデータ内に前回更新なし＝それ以上）。この値の大きい順に表示",
        f"【VCP】2.まで同じ。ボラティリティ収縮をZigZag（{vc.get('zigzag_pct', 5)}%反転）で検出し、"
        "各項目を0〜1で採点し重み付き合計（前日までの株価で判定）。重み: 最後の収縮10%以内20・直近の値幅/ATRが過去1年の下位20% 20・"
        "最後の収縮の出来高が50日平均の0.7倍以下20・各収縮が前回の0.75倍以下15・高値横ばい10・収縮2〜6回5・最初の収縮35%以内5・安値切り上げ5。"
        f"スコア {vc.get('min_score', 0.8)} 以上を表示",
        f"【VCP】状態: ピボット（最後の収縮の高値）を当日終値で上抜け＆出来高が50日平均の{vc.get('breakout_volume', 1.5)}倍以上=ブレイク、"
        "上抜けたが出来高不足=上抜け*、ピボット以下=ピボット中",
        f"【出来高急増】東証{'・'.join(cfg.get('universe', {}).get('markets', []))}の全銘柄（時価総額の制約なし）で、"
        f"当日の売買代金{scfg.get('min_turnover', 5e8) / 1e8:g}億円以上。当日の売買代金 ÷ 過去{scfg.get('avg_days', 100)}営業日（当日除く）の平均売買代金 の大きい順に"
        f"{scfg.get('top_n', 20)}銘柄。売買代金は終値×出来高で近似",
        "営業益YoY = 直近四半期の営業利益の前年同期比（Yahoo Finance。決算反映が1四半期遅れることあり、決算期はチャート画面に表示）",
    ]
    common = dict(date_str=date_str, rows=rows, vcp_rows=vcp_rows, surge_rows=surge_rows, prices=prices, rs_lines=lines, condition_texts=texts,
                  universe_count=len(universe), fetched_count=rated, cfg=cfg, high_rs=high_rs,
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
