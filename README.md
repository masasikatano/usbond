# usbond — 米国債比較ダッシュボード（公開）

米国財務省証券（米国債）の一般的な比較を GitHub Pages で確認するための公開リポジトリです。
利付債とストリップス債（ゼロクーポン債）を、残存期間・利率・利回り・デュレーション等の属性で比較します。

## 公開境界（重要）

このリポジトリに置くのは公開情報と汎用計算だけです。

- 置く: 米国財務省・FRED 等の公開データ、汎用的な債券計算、比較 UI
- 置かない: 証券会社ログイン後に取得した一覧・単価・利回り・取扱有無、個人の資産額・配分ルール・購入判定

証券会社固有の購入可能銘柄への絞り込みと個人の判定ロジックは、非公開リポジトリ側で扱います。
公開 UI にはローカル JSON をブラウザ上でのみ読み込んで重ねる機能がありますが、
そのファイルはアップロードもコミットもされません。

## 現在の状態

`docs/data/latest.json` は FedInvest（Bureau of the Fiscal Service）の
End of Day 参考価格（CUSIP 別、額面100あたりクリーンプライス）です。
これは market-based Treasury special securities 向けの参考価格であり、
証券会社で実際に買える販売単価ではありません。
ストリップス債は FedInvest に含まれないため、Daily Treasury Par Yield
Curve Rates から補間した理論価格を `price_basis` で区別して載せています。
更新は GitHub Actions（火〜土 01:00 UTC）が `python -m src.update` を実行し、
変更があればコミットします。

## 使い方

```bash
python3 -m src.update   # 公開データから docs/data/latest.json を再生成
./run_local.sh          # http://127.0.0.1:8080/ で閲覧
python3 -m pytest -q    # テスト（pytest が必要）
```

GitHub Pages は branch `main` の `/docs` を公開します。
