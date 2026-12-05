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


def build_report(date_str: str, rows: list[dict], prices: dict[str, pd.DataFrame],
                 rs_lines: dict[str, pd.Series], condition_texts: list[str],
                 universe_count: int, fetched_count: int, cfg: dict,
                 archive_dates: list[str], asset_prefix: str) -> str:
    rep = cfg.get("report", {})
    days = rep.get("chart_days", 250)
    mas = rep.get("moving_averages", [10, 21, 50])
    nmax = rep.get("name_max_chars", 6)

    stocks = []
    for r in rows:
        stocks.append({
            **r,
            "short": r["name"][:nmax],
            "chart": _chart_payload(prices[r["code"]], rs_lines.get(r["code"]), days, mas),
        })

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
td{padding:12px 5px;border-bottom:1px solid var(--line);font-size:14px;white-space:nowrap}
th:first-child,td:first-child{padding-left:10px}th:last-child,td:last-child{padding-right:10px}
th.n,td.n{text-align:right}
tbody tr{cursor:pointer;-webkit-tap-highlight-color:transparent}
tbody tr:active{background:var(--card)}
td.code{color:var(--sub);font-size:12px}
td.name{font-weight:600}
.rsb{display:inline-block;min-width:30px;text-align:center;border-radius:6px;padding:2px 6px;font-weight:700;color:#fff}
.hot{color:var(--up);font-weight:700}
.warn{display:inline-block;font-size:10px;color:#b45309;border:1px solid #f59e0b;border-radius:4px;padding:0 3px;margin-left:4px;vertical-align:middle}
.empty{padding:32px 16px;color:var(--sub);text-align:center}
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
  <div class="meta">{{DATE}} 終値時点 ・ 抽出 <b>{{COUNT}}</b> 銘柄 ／ ユニバース {{UNIVERSE}}（RS算出 {{FETCHED}}）</div>
</header>
<details><summary>スクリーニング条件・過去のレポート</summary>
  <ul>{{CONDITIONS}}</ul>
  <div>株価は分割調整済み（配当調整なし）。<span class="warn">分割?</span> は直近に急変動があり分割未反映の可能性がある銘柄。</div>
  <div class="archive">{{ARCHIVE}}</div>
  <div style="margin-top:6px">チャート: <a href="https://www.tradingview.com/" target="_blank" rel="noopener" style="color:var(--accent)">TradingView Lightweight Charts</a></div>
</details>
<table>
  <thead><tr><th>コード</th><th>銘柄名</th><th class="n">RS</th><th class="n">出来<br>高比</th><th class="n">RS高値<br>日ぶり</th><th class="n">営業益<br>YoY</th></tr></thead>
  <tbody id="list"></tbody>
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

const list = document.getElementById("list");
if (!S.length) list.innerHTML = '<tr><td colspan="6" class="empty">本日、条件に合う銘柄はありませんでした。</td></tr>';
S.forEach((s,i)=>{
  const tr = document.createElement("tr");
  tr.innerHTML = `<td class="code">${esc(s.code)}</td>
    <td class="name">${esc(s.short)}${s.split_warn?'<span class="warn">分割?</span>':''}</td>
    <td class="n"><span class="rsb" style="background:${rsColor(s.rs_rating)}">${s.rs_rating}</span></td>
    <td class="n ${s.volume_ratio>=1.5?'hot':''}">${fmt(s.volume_ratio,2)}</td>
    <td class="n">${s.rs_high_days==null?"-":s.rs_high_days+(s.rs_high_days_capped?"+":"")}</td>
    <td class="n ${s.op_yoy>0?'up':s.op_yoy<0?'down':''}">${esc(s.op_yoy_label)}</td>`;
  tr.onclick = ()=>openChart(i);
  list.appendChild(tr);
});

const modal = document.getElementById("modal");
const el = document.getElementById("chart"), el2 = document.getElementById("rschart");
let chart=null, chart2=null, cur=-1, pushed=false;

function openChart(i){
  cur=i; const s=S[i];
  modal.classList.add("open");
  document.body.style.overflow="hidden";
  if (location.hash!=="#"+s.code){ history.pushState({i}, "", "#"+s.code); pushed=true; }
  document.getElementById("mname").textContent = s.name;
  const cap = s.market_cap ? ` ・ 時価総額 ${fmt(s.market_cap/1e8)}億円` : "";
  document.getElementById("msub").textContent = `${s.code} ・ ${(s.market||"").replace(/（.*）/,"")} ・ ${s.sector||""}${cap}`;
  document.getElementById("prev").disabled = i===0;
  document.getElementById("next").disabled = i===S.length-1;
  document.getElementById("stats").innerHTML =
    `<div>終値<b>${fmt(s.close,1)}</b></div><div>前日比<b class="${s.change_pct>=0?'up':'down'}">${s.change_pct>0?"+":""}${fmt(s.change_pct,2)}%</b></div>`+
    `<div>RSレーティング<b>${s.rs_rating}</b></div><div>出来高比<b>${fmt(s.volume_ratio,2)}</b></div>`+
    `<div>RS高値更新<b>${s.rs_high_days==null?"-":s.rs_high_days+(s.rs_high_days_capped?"日以上":"日ぶり")}</b></div>`+
    `<div>営業益YoY<b class="${s.op_yoy>0?'up':s.op_yoy<0?'down':''}">${esc(s.op_yoy_label)}</b></div>`+
    `<div style="grid-column:span 2">決算期<b>${s.op_period?esc(s.op_period.replace("-","/"))+"期（四半期）":"-"}</b></div>`;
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
  const range={from:Math.max(0,n-130),to:n+2};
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
