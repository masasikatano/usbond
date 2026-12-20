# latest.json スキーマ

```json
{
  "generated_at": "ISO 8601 文字列、またはサンプル時は null",
  "source": "出典の説明",
  "sample": true,
  "items": [
    {
      "id": "一意な銘柄ID（実データでは CUSIP 等）",
      "kind": "coupon | strip",
      "coupon_rate_pct": 4.0,
      "maturity": "2036-11-15",
      "remaining_years": 9.9,
      "price": 101.65,
      "ytm_pct": 4.79,
      "modified_duration": 7.8
    }
  ]
}
```

欠測値は `null` とし、行は消さない。
