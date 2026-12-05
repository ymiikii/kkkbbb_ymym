"""HTMLレポート生成（銘柄をタップするとページ内でチャートが開く）。"""
from __future__ import annotations

import html
import json
import math
from pathlib import Path

import pandas as pd


def _chart_payload(df: pd.DataFrame, days: int, mas: list[int]) -> dict:
    full = df.copy()
    for p in mas:
        full[f"ma{p}"] = full["Close"].rolling(p).mean()
    d = full.tail(days)
    t = [i.strftime("%Y-%m-%d") for i in d.index]

    def r(x):
        return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 2)

    return {
        "t": t,
        "o": [r(x) for x in d["Open"]],
        "h": [r(x) for x in d["High"]],
        "l": [r(x) for x in d["Low"]],
        "c": [r(x) for x in d["Close"]],
        "v": [int(x) if not pd.isna(x) else 0 for x in d["Volume"]],
        "ma": {str(p): [r(x) for x in d[f"ma{p}"]] for p in mas},
    }


def build_report(date_str: str, rows: list[dict], prices: dict[str, pd.DataFrame],
                 condition_texts: list[str], universe_count: int, fetched_count: int,
                 cfg: dict, archive_dates: list[str], asset_prefix: str) -> str:
    rep = cfg.get("report", {})
    days = rep.get("chart_days", 250)
    mas = rep.get("moving_averages", [5, 25, 75])

    stocks = []
    for r in rows:
        stocks.append({**r, "chart": _chart_payload(prices[r["code"]], days, mas)})

    data_json = json.dumps({"stocks": stocks, "mas": mas}, ensure_ascii=False,
                           separators=(",", ":")).replace("</", "<\\/")

    cond_html = "".join(f"<li>{html.escape(t)}</li>" for t in condition_texts)
    archive_html = "".join(
        f'<a href="{asset_prefix}archive/{d}.html">{d}</a>' for d in archive_dates[:30]
    )

    return TEMPLATE.replace("{{DATE}}", html.escape(date_str)) \
        .replace("{{COUNT}}", str(len(rows))) \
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
:root{--bg:#fff;--fg:#1a1a1a;--sub:#6b7280;--line:#e5e7eb;--card:#f9fafb;--up:#e0393e;--down:#1f8a4c;--accent:#2563eb}
@media (prefers-color-scheme:dark){:root{--bg:#111318;--fg:#e8e8ea;--sub:#9aa0aa;--line:#2a2e36;--card:#1a1d24;--accent:#60a5fa}}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Hiragino Sans","Noto Sans JP",sans-serif;background:var(--bg);color:var(--fg);-webkit-text-size-adjust:100%}
header{padding:16px 16px 8px}
h1{font-size:20px;margin:0 0 4px}
.meta{color:var(--sub);font-size:13px}
details{margin:8px 16px;font-size:13px;color:var(--sub)}
details ul{margin:6px 0;padding-left:20px}
.archive{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.archive a{color:var(--accent);text-decoration:none;border:1px solid var(--line);border-radius:6px;padding:2px 6px}
.list{list-style:none;margin:0;padding:0 8px 24px}
.item{display:grid;grid-template-columns:1fr auto;gap:2px 12px;padding:12px 8px;border-bottom:1px solid var(--line);cursor:pointer;-webkit-tap-highlight-color:transparent}
.item:active{background:var(--card)}
.name{font-weight:600;font-size:15px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.code{color:var(--sub);font-weight:400;font-size:12px;margin-right:6px}
.price{text-align:right;font-variant-numeric:tabular-nums;font-weight:600}
.sub{color:var(--sub);font-size:12px;font-variant-numeric:tabular-nums}
.chg{text-align:right;font-size:13px;font-variant-numeric:tabular-nums}
.up{color:var(--up)}.down{color:var(--down)}
.warn{display:inline-block;font-size:11px;color:#b45309;border:1px solid #f59e0b;border-radius:4px;padding:0 4px;margin-left:4px}
.empty{padding:32px 16px;color:var(--sub);text-align:center}
#modal{position:fixed;inset:0;background:var(--bg);display:none;flex-direction:column;z-index:10}
#modal.open{display:flex}
.mhead{display:flex;align-items:center;gap:8px;padding:10px 12px;padding-top:max(10px,env(safe-area-inset-top));border-bottom:1px solid var(--line)}
.mhead .ttl{flex:1;min-width:0}
.mhead .ttl b{display:block;font-size:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mhead .ttl span{display:block;font-size:12px;color:var(--sub);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.btn{border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:8px;padding:8px 12px;font-size:15px;cursor:pointer}
#chart{flex:1;min-height:0}
.legend{display:flex;gap:12px;flex-wrap:wrap;padding:6px 12px;font-size:12px;color:var(--sub);font-variant-numeric:tabular-nums}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;padding:8px 12px;padding-bottom:max(8px,env(safe-area-inset-bottom));border-top:1px solid var(--line);font-size:12px}
.stats div{color:var(--sub)}.stats b{display:block;color:var(--fg);font-size:13px;font-variant-numeric:tabular-nums}
.links{padding:0 12px 8px;font-size:12px}.links a{color:var(--accent);margin-right:12px}
</style>
</head>
<body>
<header>
  <h1>日本株スクリーニング</h1>
  <div class="meta">{{DATE}} 終値時点 ・ 抽出 <b>{{COUNT}}</b> 銘柄 ／ 対象 {{UNIVERSE}}（取得 {{FETCHED}}）</div>
</header>
<details><summary>スクリーニング条件・過去のレポート</summary>
  <ul>{{CONDITIONS}}</ul>
  <div>株価は分割調整済み（配当調整なし）。<span class="warn">分割?</span> は直近に急変動があり、分割が未反映の可能性がある銘柄です。</div>
  <div class="archive">{{ARCHIVE}}</div>
</details>
<ul class="list" id="list"></ul>

<div id="modal" role="dialog" aria-modal="true">
  <div class="mhead">
    <button class="btn" id="close" aria-label="閉じる">✕</button>
    <div class="ttl"><b id="mname"></b><span id="msub"></span></div>
    <button class="btn" id="prev" aria-label="前の銘柄">‹</button>
    <button class="btn" id="next" aria-label="次の銘柄">›</button>
  </div>
  <div class="legend" id="legend"></div>
  <div id="chart"></div>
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

const list = document.getElementById("list");
if (!S.length) list.innerHTML = '<li class="empty">本日、条件に合う銘柄はありませんでした。</li>';
S.forEach((s,i)=>{
  const li = document.createElement("li");
  li.className = "item";
  const cls = s.change_pct>0?"up":s.change_pct<0?"down":"";
  li.innerHTML = `<div class="name"><span class="code">${esc(s.code)}</span>${esc(s.name)}${s.split_warn?'<span class="warn">分割?</span>':''}</div>
    <div class="price">${fmt(s.close,1)}</div>
    <div class="sub">出来高 ${fmt(s.volume_ratio,1)}倍 ・ RSI ${fmt(s.rsi,0)} ・ ${esc(s.sector)}</div>
    <div class="chg ${cls}">${s.change_pct>0?"+":""}${fmt(s.change_pct,2)}%</div>`;
  li.onclick = ()=>openChart(i);
  list.appendChild(li);
});

const modal = document.getElementById("modal");
const el = document.getElementById("chart");
let chart=null, cur=-1, pushed=false;

function openChart(i){
  cur=i; const s=S[i];
  modal.classList.add("open");
  document.body.style.overflow="hidden";
  if (location.hash!=="#"+s.code){ history.pushState({i}, "", "#"+s.code); pushed=true; }
  document.getElementById("mname").textContent = s.name;
  document.getElementById("msub").textContent = `${s.code} ・ ${(s.market||"").replace(/（.*）/,"")} ・ ${s.sector||""}`;
  document.getElementById("prev").disabled = i===0;
  document.getElementById("next").disabled = i===S.length-1;
  document.getElementById("stats").innerHTML =
    `<div>終値<b>${fmt(s.close,1)}</b></div><div>前日比<b class="${s.change_pct>=0?'up':'down'}">${s.change_pct>0?"+":""}${fmt(s.change_pct,2)}%</b></div>`+
    `<div>出来高倍率<b>${fmt(s.volume_ratio,2)}</b></div><div>RSI(14)<b>${fmt(s.rsi,1)}</b></div>`;
  document.getElementById("links").innerHTML =
    `<a href="https://finance.yahoo.co.jp/quote/${s.code}.T" target="_blank" rel="noopener">Yahoo!ファイナンス</a>`+
    `<a href="https://kabutan.jp/stock/?code=${s.code}" target="_blank" rel="noopener">株探</a>`;
  draw(s);
}

function draw(s){
  if (chart){ chart.remove(); chart=null; }
  const fg=css("--fg"), line=css("--line"), bg=css("--bg");
  chart = LightweightCharts.createChart(el,{
    autoSize:true,
    layout:{background:{color:bg},textColor:fg,fontSize:11},
    grid:{vertLines:{color:line},horzLines:{color:line}},
    rightPriceScale:{borderColor:line,scaleMargins:{top:0.05,bottom:0.25}},
    timeScale:{borderColor:line},
    crosshair:{mode:0},
    localization:{locale:"ja-JP",dateFormat:"yyyy/MM/dd"},
  });
  const c=s.chart, up=css("--up"), down=css("--down");
  const candles = chart.addCandlestickSeries({upColor:up,downColor:down,borderUpColor:up,borderDownColor:down,wickUpColor:up,wickDownColor:down});
  candles.setData(c.t.map((t,k)=>({time:t,open:c.o[k],high:c.h[k],low:c.l[k],close:c.c[k]})).filter(x=>x.open!=null&&x.close!=null));
  const vol = chart.addHistogramSeries({priceFormat:{type:"volume"},priceScaleId:"vol",lastValueVisible:false,priceLineVisible:false});
  chart.priceScale("vol").applyOptions({scaleMargins:{top:0.8,bottom:0}});
  vol.setData(c.t.map((t,k)=>({time:t,value:c.v[k],color:(c.c[k]>=c.o[k]?up:down)+"66"})));
  const maSeries = DATA.mas.map((p,j)=>{
    const ser = chart.addLineSeries({color:MA_COLORS[j%MA_COLORS.length],lineWidth:1,priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false});
    ser.setData(c.t.map((t,k)=>({time:t,value:c.ma[p][k]})).filter(x=>x.value!=null));
    return [p,ser];
  });
  const n=c.t.length;
  chart.timeScale().setVisibleLogicalRange({from:Math.max(0,n-120),to:n+2});
  const legend=document.getElementById("legend");
  const showLegend=k=>{
    if(k==null||k<0||k>=n) k=n-1;
    legend.innerHTML = `<span>${c.t[k]}</span><span>始${fmt(c.o[k],1)} 高${fmt(c.h[k],1)} 安${fmt(c.l[k],1)} 終${fmt(c.c[k],1)}</span><span>出来高 ${fmt(c.v[k])}</span>`+
      DATA.mas.map((p,j)=>`<span style="color:${MA_COLORS[j%MA_COLORS.length]}">MA${p} ${fmt(c.ma[p][k],1)}</span>`).join("");
  };
  showLegend();
  chart.subscribeCrosshairMove(p=>{ showLegend(p&&p.logical!=null?Math.round(p.logical):null); });
}

function closeChart(fromPop){
  modal.classList.remove("open");
  document.body.style.overflow="";
  if (chart){ chart.remove(); chart=null; }
  cur=-1;
  if(fromPop) { pushed=false; return; }
  if(pushed){ pushed=false; history.back(); } else history.replaceState(null,"",location.pathname+location.search);
}
function move(d){ const j=cur+d; if(j>=0&&j<S.length){ history.replaceState({i:j},"","#"+S[j].code); openChart(j);} }
document.getElementById("close").onclick=()=>closeChart(false);
document.getElementById("prev").onclick=()=>move(-1);
document.getElementById("next").onclick=()=>move(1);
document.addEventListener("keydown",e=>{ if(cur<0)return; if(e.key==="Escape")closeChart(false); if(e.key==="ArrowLeft")move(-1); if(e.key==="ArrowRight")move(1); });
window.addEventListener("popstate",()=>{
  const i=S.findIndex(s=>"#"+s.code===location.hash);
  if(i>=0) openChart(i); else if(cur>=0) closeChart(true);
});
if(location.hash){ const i=S.findIndex(s=>"#"+s.code===location.hash); if(i>=0) openChart(i); }
</script>
</body>
</html>
"""
