# Architecture

```text
公開データ源（FedInvest 価格表、Daily Treasury Par Yield Curve Rates）
  -> src/update.py（取得・正規化・利回り/デュレーション計算）
  -> docs/data/latest.json
  -> docs/index.html（表・フィルタ・ソート）
       + ローカル JSON 上書き（ブラウザ内のみ、送信なし）
```

- `src/bond_math.py`: キャッシュフロー、価格⇔利回り、デュレーション等の汎用計算。
  証券会社固有の条件は含めない。
- UI はビルドツールなしのバニラ JS。Pages は `main` の `/docs`。
- 定期更新は GitHub Actions（`.github/workflows/update.yml`、火〜土 01:00 UTC）。
- 非公開側（判定ロジック）はこのリポジトリの `latest.json` と計算仕様を入力として使う。
  逆向き（非公開データの公開側へのコミット）はしない。
