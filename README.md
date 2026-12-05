# 日本株スクリーニング（平日自動実行）

平日の大引け後（17:00 JST）に GitHub Actions で東証銘柄をスクリーニングし、
結果を GitHub Pages に HTML で公開します。一覧の銘柄をタップすると、
ページ内でローソク足チャート（移動平均線・出来高付き）が開きます。

## 仕組み

| 項目 | 内容 |
|---|---|
| ユニバース | 東証プライム・スタンダード・グロース（内国株式）のうち時価総額500億円以上（Yahooの時価総額、7日ごとに更新） |
| 条件1 | RSレーティング70以上（0.4×3か月＋0.2×6か月＋0.2×9か月＋0.2×12か月の騰落率を、ユニバース内で1〜99に順位付け） |
| 条件2 | トレンドテンプレート: 終値＞50日線＞100日線＞200日線、200日線が1か月（21営業日）以上上向き、52週安値から+30%以上、52週高値から−25%以内 |
| 条件3 | RSライン（株価÷TOPIX）が252営業日高値を更新（TOPIXは連動ETF 1306 で代用） |
| 条件3（VCP） | 条件2まで同じ。ZigZag（5%反転）で高値・安値を検出し、各項目を0〜1で採点し重み付き合計（前日まで）。重み: 最後の収縮10%以内20、値幅/ATRの低さ20、出来高減少20、収縮の漸減15、高値横ばい10、回数5、最初の収縮35%以内5、安値切り上げ5。スコア0.8以上を表示し、当日終値でピボット（最後の収縮の高値）上抜け＋出来高1.5倍以上ならブレイク。設定は `config.yaml` の `vcp` |
| 一覧表示（RSライン） | コード・銘柄名（6文字）・RSレーティング・出来高比（当日÷直近50日平均）・RS高値更新が何日ぶりか・直近四半期の営業利益YoY。「何日ぶり」の大きい順。タップで株価＋RSラインのチャート |
| 株価 | yfinance（`auto_adjust=False` → **株式分割のみ調整**、配当調整なし） |
| 実行 | `.github/workflows/screening.yml`（平日 08:00 UTC、祝日・年末年始はスキップ） |
| 出力 | `public/` → `gh-pages` ブランチ（最新1コミットのみ保持）を GitHub Pages で公開 |
| 過去分 | 直近60営業日分を `archive/YYYY-MM-DD.html` に保持 |

## 初回セットアップ（GitHub 上で1回だけ）

1. **Actions** タブ → `daily-screening` → **Run workflow**（`force` にチェックすると休場日でも実行）
2. **Settings → Pages → Build and deployment** で Source を **Deploy from a branch**、Branch を **gh-pages** / **(root)** にして Save
3. 完了後、`https://<ユーザー名>.github.io/<リポジトリ名>/` で結果を確認

## 条件の変更

`config.yaml` を編集して push するだけです（時価総額の下限、RSレーティングの下限、重み、高値判定の日数など）。

## データ補正

Yahoo のデータには、分割日前後の数日だけ株価が 1/10 などになる誤りがあります（例: 1306 の 2026/3/30〜31）。
数日で元の水準に戻る整数倍の跳ねは自動で補正します（`screener/fetch.py`）。

## ローカル実行

```bash
pip install -r requirements.txt
python main.py --force                 # 全対象で実行
python main.py --force --codes 7203 6758   # 銘柄を絞って試す
# 結果: public/index.html
```

## 注意

- yfinance は Yahoo Finance の非公式 API です。仕様変更で取得できなくなる可能性があります。
- 分割直後は Yahoo 側に分割が反映されるまで数日かかることがあり、その銘柄には「分割?」マークを表示します。
- リポジトリと結果ページは公開されます。
- チャート描画: [TradingView Lightweight Charts](https://github.com/tradingview/lightweight-charts)（Apache-2.0、`web/assets/`）
