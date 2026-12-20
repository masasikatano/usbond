# latest.json スキーマ

```json
{
  "generated_at": "生成時刻（ISO 8601, UTC）",
  "price_date": "FedInvest 価格日（End of Day 価格が揃った直近営業日）",
  "settlement_date": "受渡日（価格日の翌営業日、土日のみ除外）",
  "par_curve_date": "パーイールドカーブの日付",
  "source": "出典の説明",
  "sample": false,
  "items": [
    {
      "id": "CUSIP（ストリップス理論価格行は strip-<年数>y-theoretical）",
      "kind": "coupon | bill | tips | frn | strip",
      "security_type": "FedInvest の SECURITY_TYPE",
      "coupon_rate_pct": 3.5,
      "maturity": "2028-12-15",
      "remaining_years": 1.993,
      "price": 97.53125,
      "buy_price": 97.546875,
      "sell_price": 97.53125,
      "end_of_day_price": 97.53125,
      "price_basis": "fedinvest_end_of_day | theoretical_par_curve",
      "yield_kind": "nominal | real | discount | floating",
      "ytm_pct": 4.8145,
      "accrued_interest": 0.000288,
      "macaulay_duration": 1.894,
      "modified_duration": 1.849,
      "convexity": 3.9
    }
  ]
}
```

- `price` は額面100あたりクリーンプライス。FedInvest 行は End of Day 価格。
- FedInvest 価格は参考価格であり、証券会社の販売単価ではない。
- TIPS の `ytm_pct` は実質利回り。FRN は利率リセットのため `ytm_pct` 等は null。
- 欠測値は `null` とし、行は消さない。
