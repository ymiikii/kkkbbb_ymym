"""HTMLレポート生成（銘柄をタップするとページ内でチャートが開く）。"""
from __future__ import annotations

import html
import json
from pathlib import Path

import pandas as pd


def _r(x):
    return None if x is None or pd.isna(x) else round(float(x), 2)


def _chart_payload(df: pd.DataFrame, line: pd.Series | None, days: int, mas: list[int]) -> dict:
    full = df.copy()
    for p in mas:
        full[f"ma{p}"] = full["Close"].rolling(p).mean()
    if line is not None:
        full["rs"] = line.reindex(full.index)
        full["rs_hi"] = full["rs"].rolling(252, min_periods=1).max()
    d = full.tail(days)
    out = {
        "t": [i.strftime("%Y-%m-%d") for i in d.index],
        "o": [_r(x) for x in d["Open"]],
        "h": [_r(x) for x in d["High"]],
        "l": [_r(x) for x in d["Low"]],
        "c": [_r(x) for x in d["Close"]],
        "v": [0 if pd.isna(x) else int(x) for x in d["Volume"]],
        "ma": {str(p): [_r(x) for x in d[f"ma{p}"]] for p in mas},
    }
    if line is not None:
        out["rs"] = [_r(x) for x in d["rs"]]
        out["rs_hi"] = [_r(x) for x in d["rs_hi"]]
    return out


def build_report(date_str: str, rows: list[dict], vcp_rows: list[dict], surge_rows: list[dict],
                 prices: dict[str, pd.DataFrame], rs_lines: dict[str, pd.Series],
                 condition_texts: list[str], universe_count: int, fetched_count: int,
                 cfg: dict, archive_dates: list[str], asset_prefix: str) -> str:
    rep = cfg.get("report", {})
    days = rep.get("chart_days", 250)
    mas = rep.get("moving_averages", [10, 21, 50])
    nmax = rep.get("name_max_chars", 6)

    # 2つのリストで同じ銘柄が出てもチャートデータは1つにまとめる
    stocks: dict[str, dict] = {}
    for r in rows + vcp_rows + surge_rows:
        code = r["code"]
        if code not in stocks:
            stocks[code] = {"short": r["name"][:nmax],
                            "chart": _chart_payload(prices[code], rs_lines.get(code), days, mas)}
        stocks[code].update(r)
    data = {"stocks": stocks, "mas": mas,
            "lists": {"rs": [r["code"] for r in rows], "vcp": [r["code"] for r in vcp_rows],
                      "surge": [r["code"] for r in surge_rows]},
            "theme": {"top_n": int(rep.get("theme_top_n", 10)),
                      "report_url": rep.get("theme_report_url", "")}}
    data_json = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    cond_html = "".join(f"<li>{html.escape(t)}</li>" for t in condition_texts)
    archive_html = "".join(
        f'<a href="{asset_prefix}archive/{d}.html">{d}</a>' for d in archive_dates[:30]
    )

    return TEMPLATE.replace("{{DATE}}", html.escape(date_str)) \
        .replace("{{COUNT}}", str(len(rows))) \
        .replace("{{VCOUNT}}", str(len(vcp_rows))) \
        .replace("{{SURGE_DESC}}", "売買代金{:g}億円以上・過去{}日平均比 上位{}".format(
            cfg.get("surge", {}).get("min_turnover", 5e8) / 1e8, cfg.get("surge", {}).get("avg_days", 100),
            cfg.get("surge", {}).get("top_n", 20))) \
        .replace("{{VMIN}}", str(cfg.get("vcp", {}).get("min_score", 0.8))) \
        .replace("{{UNIVERSE}}", f"{universe_count:,}") \
        .replace("{{FETCHED}}", f"{fetched_count:,}") \
        .replace("{{CONDITIONS}}", cond_html) \
        .replace("{{ARCHIVE}}", archive_html or "<span>なし</span>") \
        .replace("{{ASSET}}", asset_prefix) \
        .replace("{{DATA}}", data_json)


def write_site(site_dir: Path, date_str: str, page_for_index: str, page_for_archive: str) -> None:
    (site_dir / "archive").mkdir(parents=True, exist_ok=True)
    (site_dir / "archive" / f"{date_str}.html").write_text(page_for_archive, encoding="utf-8")
    (site_dir / "index.html").write_text(page_for_index, encoding="utf-8")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>日本株スクリーニング {{DATE}}</title>
<style>
:root{--bg:#fff;--fg:#1a1a1a;--sub:#6b7280;--line:#e5e7eb;--card:#f3f4f6;--up:#e0393e;--down:#1f8a4c;--accent:#2563eb;--rs:#2563eb}
@media (prefers-color-scheme:dark){:root{--bg:#111318;--fg:#e8e8ea;--sub:#9aa0aa;--line:#2a2e36;--card:#1d2028;--accent:#60a5fa;--rs:#60a5fa}}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Hiragino Sans","Noto Sans JP",sans-serif;background:var(--bg);color:var(--fg);-webkit-text-size-adjust:100%}
header{padding:16px 16px 8px}
h1{font-size:20px;margin:0 0 4px}
.meta{color:var(--sub);font-size:13px}
details{margin:8px 16px;font-size:13px;color:var(--sub)}
details ul{margin:6px 0;padding-left:20px}
.archive{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.archive a{color:var(--accent);text-decoration:none;border:1px solid var(--line);border-radius:6px;padding:2px 6px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th{position:sticky;top:0;background:var(--bg);font-size:11px;line-height:1.25;color:var(--sub);font-weight:500;text-align:left;padding:6px 5px;border-bottom:1px solid var(--line);vertical-align:bottom}
td{padding:8px 5px;border-bottom:1px solid var(--line);font-size:14px;white-space:nowrap}
th:first-child,td:first-child{padding-left:10px}th:last-child,td:last-child{padding-right:10px}
th.n,td.n{text-align:right}
tbody tr{cursor:pointer;-webkit-tap-highlight-color:transparent}
tbody tr:active{background:var(--card)}
td.name .code{display:block;color:var(--sub);font-size:11px;font-weight:400;line-height:1.2}
td.name{font-weight:600}
.rsb{display:inline-block;min-width:30px;text-align:center;border-radius:6px;padding:2px 6px;font-weight:700;color:#fff}
.hot{color:var(--up);font-weight:700}
.warn{display:inline-block;font-size:10px;color:#b45309;border:1px solid #f59e0b;border-radius:4px;padding:0 3px;margin-left:4px;vertical-align:middle}
.empty{padding:20px 16px;color:var(--sub);text-align:center;white-space:normal}
h2{font-size:16px;margin:22px 10px 4px}h2 small{font-size:12px;color:var(--sub);font-weight:400;margin-left:6px}
.note{font-size:11px;color:var(--sub);padding:6px 10px 28px;margin:0;line-height:1.9}
.copyrow{display:flex;align-items:center;gap:10px;padding:4px 10px 8px}
.copybtn{font-size:13px;padding:7px 12px;white-space:nowrap;flex:none}
.copymsg{font-size:12px;color:var(--sub)}
.st{display:inline-block;font-size:11px;border-radius:5px;padding:1px 5px;font-weight:600;white-space:nowrap}
.st-b{background:var(--up);color:#fff}.st-u{background:#f59e0b;color:#fff}.st-p{background:var(--card);color:var(--sub);border:1px solid var(--line)}
#modal{position:fixed;inset:0;background:var(--bg);display:none;flex-direction:column;z-index:10}
#modal.open{display:flex}
.mhead{display:flex;align-items:center;gap:8px;padding:10px 12px;padding-top:max(10px,env(safe-area-inset-top));border-bottom:1px solid var(--line)}
.mhead .ttl{flex:1;min-width:0}
.mhead .ttl b{display:block;font-size:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mhead .ttl span{display:block;font-size:12px;color:var(--sub);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.btn{border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:8px;padding:8px 12px;font-size:15px;cursor:pointer}
.btn:disabled{opacity:.35}
.legend{display:flex;gap:10px;flex-wrap:wrap;padding:4px 12px;font-size:11px;color:var(--sub);font-variant-numeric:tabular-nums;min-height:22px}
.plabel{font-size:11px;color:var(--sub);padding:2px 12px 0;border-top:1px solid var(--line)}
#chart{flex:3;min-height:0}
#rschart{flex:1.6;min-height:0}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;padding:8px 12px;padding-bottom:max(8px,env(safe-area-inset-bottom));border-top:1px solid var(--line);font-size:11px}
.stats div{color:var(--sub)}.stats b{display:block;color:var(--fg);font-size:13px;font-variant-numeric:tabular-nums}
.up,.stats b.up{color:var(--up)}.down,.stats b.down{color:var(--down)}
.links{padding:4px 12px;font-size:12px}.links a{color:var(--accent);margin-right:12px}
</style>
</head>
<body>
<header>
  <h1>日本株スクリーニング</h1>
  <div class="meta">{{DATE}} 終値時点 ・ ユニバース {{UNIVERSE}}（RS算出 {{FETCHED}}）</div>
</header>
<details><summary>過去のレポート</summary>
  <div class="archive">{{ARCHIVE}}</div>
  <div style="margin-top:6px">チャート: <a href="https://www.tradingview.com/" target="_blank" rel="noopener" style="color:var(--accent)">TradingView Lightweight Charts</a></div>
</details>
<h2>RSライン52週高値更新 <small>{{COUNT}} 銘柄</small></h2>
<div class="copyrow"><button class="btn copybtn" id="copy-rs" type="button">コピー</button><span class="copymsg"></span></div>
<table>
  <thead><tr><th>コード<br>銘柄名</th><th class="n">RS</th><th class="n">出来<br>高比</th><th class="n">RS高値<br>日ぶり</th><th class="n">営業益<br>YoY</th></tr></thead>
  <tbody id="list-rs"></tbody>
</table>
<h2>ボラティリティ収縮（VCP） <small>{{VCOUNT}} 銘柄</small></h2>
<div class="copyrow"><button class="btn copybtn" id="copy-vcp" type="button">コピー</button><span class="copymsg"></span></div>
<table>
  <thead><tr><th>コード<br>銘柄名</th><th class="n">RS</th><th class="n">出来<br>高比</th><th class="n">スコア</th><th>状態</th><th class="n">営業益<br>YoY</th></tr></thead>
  <tbody id="list-vcp"></tbody>
</table>
<h2>出来高急増</h2>
<div class="copyrow"><button class="btn copybtn" id="copy-surge" type="button">コピー</button><span class="copymsg"></span></div>
<table>
  <thead><tr><th>コード<br>銘柄名</th><th class="n">売買代金<br>倍率</th><th class="n">当日<br>騰落率</th><th class="n">時価<br>総額</th></tr></thead>
  <tbody id="list-surge"></tbody>
</table>

<div id="modal" role="dialog" aria-modal="true">
  <div class="mhead">
    <button class="btn" id="close" aria-label="閉じる">✕</button>
    <div class="ttl"><b id="mname"></b><span id="msub"></span></div>
    <button class="btn" id="prev" aria-label="前の銘柄">‹</button>
    <button class="btn" id="next" aria-label="次の銘柄">›</button>
  </div>
  <div class="legend" id="legend"></div>
  <div id="chart"></div>
  <div class="plabel" id="rslabel">RSライン（株価÷TOPIX、252営業日前=100）</div>
  <div id="rschart"></div>
  <div class="links" id="links"></div>
  <div class="stats" id="stats"></div>
</div>

<script src="{{ASSET}}assets/lightweight-charts.standalone.production.js"></script>
<script>
const DATA = {{DATA}};
const S = DATA.stocks;
const MA_COLORS = ["#f59e0b","#8b5cf6","#06b6d4","#ec4899"];
const fmt = (n,d=0)=> n==null||isNaN(n) ? "-" : n.toLocaleString("ja-JP",{minimumFractionDigits:d,maximumFractionDigits:d});
const esc = x => String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const rsColor = r => r>=90?"#15803d":r>=80?"#16a34a":"#65a30d";

const LISTS = DATA.lists;
const yoyCell = s => `<td class="n ${s.op_yoy>0?'up':s.op_yoy<0?'down':''}">${esc(s.op_yoy_label)}</td>`;
const stBadge = st => st==="ブレイク"?'<span class="st st-b">ブレイク</span>':st&&st.startsWith("上抜け")?'<span class="st st-u">上抜け*</span>':'<span class="st st-p">ピボット中</span>';
function head(s){
  return `<td class="name"><span class="code">${esc(s.code)}</span>${esc(s.short)}${s.split_warn?'<span class="warn">分割?</span>':''}</td>
    <td class="n"><span class="rsb" style="background:${rsColor(s.rs_rating)}">${s.rs_rating}</span></td>
    <td class="n ${s.volume_ratio>=1.5?'hot':''}">${fmt(s.volume_ratio,2)}</td>`;
}
const CELLS = {
  rs: s => head(s) + `<td class="n">${s.rs_high_days==null?"-":s.rs_high_days+(s.rs_high_days_capped?"+":"")}</td>` + yoyCell(s),
  vcp: s => head(s) + `<td class="n">${fmt(s.vcp_score,2)}</td><td>${stBadge(s.vcp_status)}</td>` + yoyCell(s),
  surge: s => `<td class="name"><span class="code">${esc(s.code)}</span>${esc(s.short)}</td>
    <td class="n"><b>${fmt(s.turnover_ratio,1)}倍</b></td>
    <td class="n ${s.change_pct>0?'up':s.change_pct<0?'down':''}">${s.change_pct>0?"+":""}${fmt(s.change_pct,2)}%</td>
    <td class="n">${capText(s.market_cap)}</td>`,
};
function capText(v){
  if (v==null) return "-";
  const oku = v/1e8;
  return oku>=10000 ? fmt(oku/10000,1)+"兆" : fmt(oku)+"億";
}

// 出来高急増: Claude に理由を聞く文章をコピー
const DATE_JP = "{{DATE}}".replace(/-0?/g,"/");   // 2026-12-04 → 2026/12/4
function surgePrompt(){
  const items = (LISTS.surge||[]).map(code=>{
    const s=S[code];
    const chg=(s.change_pct>0?"+":"")+fmt(s.change_pct,1)+"%";
    return `${s.code} ${s.name}（${fmt(s.turnover_ratio,1)}倍、${chg}）`;
  });
  return `${DATE_JP}に以下の銘柄の売買代金が急増しました（カッコ内は過去100日平均比と当日騰落率）。それぞれについて、考えられる理由を推察してください。\n`+items.join("、");
}
async function copyText(t){
  try { await navigator.clipboard.writeText(t); return true; }
  catch(e){
    const ta=document.createElement("textarea"); ta.value=t; ta.setAttribute("readonly","");
    ta.style.position="fixed"; ta.style.opacity="0"; document.body.appendChild(ta); ta.select();
    let ok=false; try{ ok=document.execCommand("copy"); }catch(_){}
    document.body.removeChild(ta); return ok;
  }
}
// RSライン・VCP: 相場テーマとの合致度を Claude に評価させる文章
const THEME = DATA.theme || {top_n:10, report_url:""};
const THEME_TITLE = {rs:"RSライン52週高値更新", vcp:"ボラティリティ収縮（VCP）"};
function themePrompt(name){
  const all = LISTS[name]||[], codes = all.slice(0, THEME.top_n);
  const items = codes.map(code=>{
    const s=S[code], f=[`RS ${s.rs_rating}`];
    if (name==="vcp") f.push(`VCPスコア${fmt(s.vcp_score,2)}`, s.vcp_status);
    f.push(`営業益${s.op_yoy_label||"-"}`);
    return `${s.code} ${s.name}（${f.join("、")}）`;
  });
  const scope = all.length>codes.length ? `（全${all.length}銘柄のうち上位${codes.length}銘柄）` : "";
  const ref = THEME.report_url ? `「日本株 投資家関心事項 週次レポート」（${THEME.report_url}）` : "「日本株 投資家関心事項 週次レポート」";
  const note = name==="vcp" ? "RS＝RSレーティング、VCPスコア＝0〜1、状態＝当日のピボット判定、営業益＝直近四半期の前年同期比" : "RS＝RSレーティング、営業益＝直近四半期の前年同期比";
  return `${DATE_JP}の日本株スクリーニングで「${THEME_TITLE[name]}」に該当した銘柄です${scope}。
各銘柄が現在の相場テーマにどれだけ合っているかを評価してください。

【手順】
1. まず${ref}の最新号を読み、いま注目されているテーマを整理してください。足りない部分はWeb検索で直近1〜2週間のニュースから補ってください。
2. 各銘柄の主な事業・収益源をWeb検索も使って確認し、1のテーマとの合致度を0〜100点で評価してください。

【採点の目安】
90〜100: 主力事業が中心テーマそのもの（業績への寄与が大きい）
70〜89: テーマに関わる事業があり、業績寄与が見込める
40〜69: 関連はあるが、業績寄与は小さいか間接的
0〜39: テーマとの関連が乏しい（個別要因で上昇している可能性）

【出力】
・最初に、参照した主要テーマを3〜7個、一行ずつ
・続いて表（点数の高い順）: コード／銘柄名／点数／合致するテーマ／根拠（1〜2文）
・最後に、70点以上の銘柄について、今後の材料（決算・政策・イベントなど）を簡潔に

【注意】
・根拠が週次レポートによるものか、それ以外の情報によるものかを区別してください
・分からないことは推測で埋めず「不明」と書いてください

【銘柄】（${note}）
${items.join("\n")}`;
}
const PROMPTS = {rs:()=>themePrompt("rs"), vcp:()=>themePrompt("vcp"), surge:surgePrompt};
for (const name of Object.keys(PROMPTS)) {
  const btn=document.getElementById("copy-"+name), msg=btn.nextElementSibling;
  if (!(LISTS[name]||[]).length) btn.disabled=true;
  btn.onclick = async ()=>{
    const ok = await copyText(PROMPTS[name]());
    msg.textContent = ok ? "コピーしました。Claudeアプリに貼り付けて送信してください" : "コピーできませんでした";
    setTimeout(()=>{ msg.textContent=""; }, 6000);
  };
}
for (const name of ["rs","vcp","surge"]) {
  const tb = document.getElementById("list-"+name);
  const codes = LISTS[name];
  if (!codes.length) tb.innerHTML = `<tr><td colspan="6" class="empty">本日、条件に合う銘柄はありませんでした。</td></tr>`;
  codes.forEach((code,i)=>{
    const tr = document.createElement("tr");
    tr.innerHTML = CELLS[name](S[code]);
    tr.onclick = ()=>openChart(name,i);
    tb.appendChild(tr);
  });
}

const modal = document.getElementById("modal");
const el = document.getElementById("chart"), el2 = document.getElementById("rschart");
let chart=null, chart2=null, curList=null, cur=-1, pushed=false;

function openChart(name,i){
  curList=name; cur=i; const s=S[LISTS[name][i]];
  modal.classList.add("open");
  document.body.style.overflow="hidden";
  const h="#"+name+"-"+s.code;
  if (location.hash!==h){ history.pushState({name,i}, "", h); pushed=true; }
  document.getElementById("mname").textContent = s.name;
  const cap = s.market_cap ? ` ・ 時価総額 ${fmt(s.market_cap/1e8)}億円` : "";
  document.getElementById("msub").textContent = `${s.code} ・ ${(s.market||"").replace(/（.*）/,"")} ・ ${s.sector||""}${cap}`;
  document.getElementById("prev").disabled = i===0;
  document.getElementById("next").disabled = i===LISTS[name].length-1;
  document.getElementById("stats").innerHTML =
    `<div>終値<b>${fmt(s.close,1)}</b></div><div>前日比<b class="${s.change_pct>=0?'up':'down'}">${s.change_pct>0?"+":""}${fmt(s.change_pct,2)}%</b></div>`+
    (s.rs_rating!=null?`<div>RSレーティング<b>${s.rs_rating}</b></div><div>出来高比<b>${fmt(s.volume_ratio,2)}</b></div>`:"")+
    (s.turnover_ratio!=null?`<div>売買代金倍率<b>${fmt(s.turnover_ratio,1)}倍</b></div><div>売買代金<b>${fmt(s.turnover/1e8,1)}億円</b></div>`:"")+
    (s.rs_high_days!=null?`<div>RS高値更新<b>${s.rs_high_days+(s.rs_high_days_capped?"日以上":"日ぶり")}</b></div>`:"")+
    (s.vcp_score!=null?`<div>VCPスコア<b>${fmt(s.vcp_score,2)}</b></div><div>状態<b>${esc(s.vcp_status)}</b></div><div>ピボット<b>${fmt(s.vcp_pivot,1)}</b></div>`+
      `<div style="grid-column:span 2">収縮<b>${(s.vcp_contractions||[]).map(c=>c.depth.toFixed(1)+"%").join(" → ")}</b></div>`+
      `<div style="grid-column:span 4;font-size:10px">内訳 最後${fmt(s.vcp_parts.last_depth,2)} 値動き${fmt(s.vcp_parts.volatility,2)} 出来高${fmt(s.vcp_parts.volume_dryup,2)} 漸減${fmt(s.vcp_parts.shrinking,2)} 高値横ばい${fmt(s.vcp_parts.highs_flat,2)} 回数${fmt(s.vcp_parts.count,2)} 最初${fmt(s.vcp_parts.first_depth,2)} 安値切上${fmt(s.vcp_parts.lows_rising,2)}</div>`:"")+
    (s.op_yoy_label!=null?`<div>営業益YoY<b class="${s.op_yoy>0?'up':s.op_yoy<0?'down':''}">${esc(s.op_yoy_label)}</b></div>`+
    `<div style="grid-column:span 2">決算期<b>${s.op_period?esc(s.op_period.replace("-","/"))+"期（四半期）":"-"}</b></div>`:"");
  document.getElementById("links").innerHTML =
    `<a href="https://finance.yahoo.co.jp/quote/${esc(s.code)}.T" target="_blank" rel="noopener">Yahoo!ファイナンス</a>`+
    `<a href="https://kabutan.jp/stock/?code=${esc(s.code)}" target="_blank" rel="noopener">株探</a>`+
    `<a href="https://www.tradingview.com/" target="_blank" rel="noopener" style="float:right;color:var(--sub)">Charts by TradingView</a>`;
  draw(s);
}

function baseOpts(showTime){
  const fg=css("--fg"), line=css("--line"), bg=css("--bg");
  return {
    autoSize:true,
    layout:{background:{color:bg},textColor:fg,fontSize:11,attributionLogo:false},
    grid:{vertLines:{color:line},horzLines:{color:line}},
    rightPriceScale:{borderColor:line,minimumWidth:84},
    timeScale:{borderColor:line,visible:showTime},
    crosshair:{mode:0},
    localization:{locale:"ja-JP",dateFormat:"yyyy/MM/dd"},
    handleScale:{axisPressedMouseMove:false},
  };
}

function draw(s){
  if (chart){ chart.remove(); chart=null; }
  if (chart2){ chart2.remove(); chart2=null; }
  const c=s.chart, n=c.t.length, up=css("--up"), down=css("--down"), rsc=css("--rs");

  // 株価チャート
  chart = LightweightCharts.createChart(el, {...baseOpts(false), rightPriceScale:{...baseOpts().rightPriceScale, scaleMargins:{top:0.05,bottom:0.22}}});
  const candles = chart.addCandlestickSeries({upColor:up,downColor:down,borderUpColor:up,borderDownColor:down,wickUpColor:up,wickDownColor:down});
  candles.setData(c.t.map((t,k)=>({time:t,open:c.o[k],high:c.h[k],low:c.l[k],close:c.c[k]})).filter(x=>x.open!=null&&x.close!=null));
  const vol = chart.addHistogramSeries({priceFormat:{type:"volume"},priceScaleId:"vol",lastValueVisible:false,priceLineVisible:false});
  chart.priceScale("vol").applyOptions({scaleMargins:{top:0.82,bottom:0}});
  vol.setData(c.t.map((t,k)=>({time:t,value:c.v[k],color:(c.c[k]>=c.o[k]?up:down)+"66"})));
  DATA.mas.forEach((p,j)=>{
    const ser = chart.addLineSeries({color:MA_COLORS[j%MA_COLORS.length],lineWidth:1,priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false});
    ser.setData(c.t.map((t,k)=>({time:t,value:c.ma[p][k]})).filter(x=>x.value!=null));
  });

  // VCP: ピボットと転換点
  if (s.vcp_pivot!=null){
    candles.createPriceLine({price:s.vcp_pivot,color:"#f59e0b",lineWidth:1,lineStyle:2,axisLabelVisible:true,title:"ピボット"});
    const first=c.t[0];
    const depth={}; (s.vcp_contractions||[]).forEach(x=>{depth[x.to]=x.depth;});
    const mk=(s.vcp_swings||[]).filter(w=>w.t>=first).map(w=>w.k==="H"
      ?{time:w.t,position:"aboveBar",color:"#f59e0b",shape:"arrowDown",text:""}
      :{time:w.t,position:"belowBar",color:"#f59e0b",shape:"arrowUp",text:depth[w.t]!=null?"-"+depth[w.t].toFixed(1)+"%":""});
    candles.setMarkers(mk);
  }

  // RSラインチャート
  chart2 = LightweightCharts.createChart(el2, {...baseOpts(true), rightPriceScale:{...baseOpts().rightPriceScale, scaleMargins:{top:0.1,bottom:0.1}}});
  const rsSer = chart2.addLineSeries({color:rsc,lineWidth:2,priceLineVisible:false,lastValueVisible:true});
  const rsData = (c.rs||[]).map((v,k)=>v==null?{time:c.t[k]}:{time:c.t[k],value:v});
  rsSer.setData(rsData);
  rsSer.createPriceLine({price:100,color:css("--sub"),lineWidth:1,lineStyle:2,axisLabelVisible:false,title:""});
  const hiSer = chart2.addLineSeries({color:css("--sub"),lineWidth:1,lineStyle:1,priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false});
  hiSer.setData((c.rs_hi||[]).map((v,k)=>v==null?{time:c.t[k]}:{time:c.t[k],value:v}));
  // 2つのチャートの表示範囲・十字線を同期
  let syncing=false;
  const sync=(a,b)=>a.timeScale().subscribeVisibleLogicalRangeChange(r=>{ if(!r||syncing)return; syncing=true; b.timeScale().setVisibleLogicalRange(r); syncing=false; });
  sync(chart,chart2); sync(chart2,chart);
  let from=n-130;
  if (curList==="vcp" && s.vcp_swings && s.vcp_swings.length){
    const k0=c.t.indexOf(s.vcp_swings[0].t);
    if (k0>=0) from=Math.min(Math.max(k0-20, n-250), n-60);   // ベース起点の少し前から、最低60本
  }
  const range={from:Math.max(0,from),to:n+2};
  chart.timeScale().setVisibleLogicalRange(range);
  chart2.timeScale().setVisibleLogicalRange(range);

  const legend=document.getElementById("legend");
  const showLegend=k=>{
    if(k==null||k<0||k>=n) k=n-1;
    legend.innerHTML = `<span>${c.t[k]}</span><span>終${fmt(c.c[k],1)}</span><span>出来高 ${fmt(c.v[k])}</span>`+
      DATA.mas.map((p,j)=>`<span style="color:${MA_COLORS[j%MA_COLORS.length]}">MA${p} ${fmt(c.ma[p][k],0)}</span>`).join("")+
      `<span style="color:${rsc}">RS ${fmt((c.rs||[])[k],1)}</span>`;
  };
  showLegend();
  const onMove=(src,dst,dstSer)=>p=>{
    const k = p&&p.logical!=null?Math.round(p.logical):null;
    showLegend(k);
    if(p&&p.time&&k!=null&&k>=0&&k<n){ const v = dst===chart2 ? (c.rs||[])[k] : c.c[k]; if(v!=null) dst.setCrosshairPosition(v,p.time,dstSer); }
    else dst.clearCrosshairPosition();
  };
  chart.subscribeCrosshairMove(onMove(chart,chart2,rsSer));
  chart2.subscribeCrosshairMove(onMove(chart2,chart,candles));
}

function closeChart(fromPop){
  modal.classList.remove("open");
  document.body.style.overflow="";
  if (chart){ chart.remove(); chart=null; }
  if (chart2){ chart2.remove(); chart2=null; }
  cur=-1; curList=null;
  if(fromPop) { pushed=false; return; }
  if(pushed){ pushed=false; history.back(); } else history.replaceState(null,"",location.pathname+location.search);
}
function move(d){ const j=cur+d, L=LISTS[curList]; if(j>=0&&j<L.length){ history.replaceState({name:curList,i:j},"","#"+curList+"-"+L[j]); openChart(curList,j);} }
function fromHash(){
  const m=location.hash.match(/^#(rs|vcp|surge)-(.+)$/); if(!m) return null;
  const i=LISTS[m[1]].indexOf(decodeURIComponent(m[2])); return i>=0?[m[1],i]:null;
}
document.getElementById("close").onclick=()=>closeChart(false);
document.getElementById("prev").onclick=()=>move(-1);
document.getElementById("next").onclick=()=>move(1);
document.addEventListener("keydown",e=>{ if(cur<0)return; if(e.key==="Escape")closeChart(false); if(e.key==="ArrowLeft")move(-1); if(e.key==="ArrowRight")move(1); });
window.addEventListener("popstate",()=>{ const h=fromHash(); if(h) openChart(...h); else if(cur>=0) closeChart(true); });
{ const h=fromHash(); if(h) openChart(...h); }
</script>
</body>
</html>
"""
