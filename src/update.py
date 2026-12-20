"""公開データ源から docs/data/latest.json を生成する。

データ源（いずれも米国政府の公開データ、キー不要）:
- FedInvest Historical Prices (Bureau of the Fiscal Service, TreasuryDirect):
  市場性米国債の CUSIP 別日次価格（Buy / Sell / End of Day、額面100あたり
  クリーンプライス）。End of Day 価格を採用する。
  注意: これは market-based Treasury special securities 向けの参考価格であり、
  証券会社で実際に買える販売単価ではない。
- ECB euro foreign exchange reference rates: ドル円は EUR/JPY ÷ EUR/USD の
  クロスレートで計算する（損益分岐為替の参考値用）。
- Daily Treasury Par Yield Curve Rates (U.S. Department of the Treasury):
  ストリップス債は FedInvest に含まれないため、パーイールドカーブを
  補間した理論価格として別枠で生成する（price_basis で区別する）。

証券会社ログイン後に取得した情報は入力にしない。
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.bond_math import (  # noqa: E402
    accrued_interest,
    convexity,
    durations_from_clean_price,
    price_from_yield,
    yield_from_price,
)

FEDINVEST_FORM_URL = "https://www.treasurydirect.gov/GA-FI/FedInvest/selectSecurityPriceDate.htm"
FEDINVEST_PRICE_URL = "https://www.treasurydirect.gov/GA-FI/FedInvest/securityPriceDetail"
PAR_CURVE_CSV_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all"
    "?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv"
)
ECB_FX_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
USER_AGENT = "usbond/1.0 (+https://github.com/masasikatano/usbond)"
OUTPUT_PATH = Path(__file__).resolve().parent.parent / "docs" / "data" / "latest.json"

PAR_CURVE_COLUMNS = {
    "1 Mo": 1 / 12,
    "1.5 Mo": 1.5 / 12,
    "2 Mo": 2 / 12,
    "3 Mo": 3 / 12,
    "4 Mo": 4 / 12,
    "6 Mo": 6 / 12,
    "1 Yr": 1.0,
    "2 Yr": 2.0,
    "3 Yr": 3.0,
    "5 Yr": 5.0,
    "7 Yr": 7.0,
    "10 Yr": 10.0,
    "20 Yr": 20.0,
    "30 Yr": 30.0,
}
STRIP_TENORS_YEARS = [1, 2, 3, 5, 7, 10, 20, 30]


def _opener() -> urllib.request.OpenerDirector:
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar())
    )
    opener.addheaders = [("User-Agent", USER_AGENT)]
    return opener


def fetch_fedinvest_xml(price_date: date) -> bytes:
    """指定日の FedInvest 価格表を XML で取得する。"""
    opener = _opener()
    form_html = opener.open(FEDINVEST_FORM_URL, timeout=60).read().decode(
        "utf-8", "replace"
    )
    match = re.search(r'name="_csrf"\s+value="([^"]+)"', form_html) or re.search(
        r'value="([^"]+)"\s+name="_csrf"', form_html
    )
    if not match:
        raise RuntimeError("FedInvest form: _csrf token not found")
    payload = urllib.parse.urlencode(
        {
            "priceDateDay": str(price_date.day),
            "priceDateMonth": str(price_date.month),
            "priceDateYear": str(price_date.year),
            "fileType": "xml",
            "xml": "XML FORMAT",
            "_csrf": match.group(1),
        }
    ).encode()
    request = urllib.request.Request(
        FEDINVEST_PRICE_URL,
        data=payload,
        headers={"Referer": FEDINVEST_FORM_URL},
    )
    return opener.open(request, timeout=60).read()


def _localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _field(record: dict[str, str], *names: str) -> str | None:
    for name in names:
        value = record.get(name.lower())
        if value not in (None, ""):
            return value
    return None


def parse_fedinvest_xml(xml_bytes: bytes) -> list[dict]:
    """FedInvest XML をレコードのリストへ変換する（要素名の揺れに寛容）。"""
    root = ET.fromstring(xml_bytes)
    records = []
    for element in root.iter():
        children = {_localname(child.tag): (child.text or "").strip() for child in element}
        cusip = _field(children, "cusip")
        if not cusip:
            continue
        records.append(
            {
                "cusip": cusip,
                "security_type": _field(children, "securitytype", "security_type") or "",
                # FedInvest の RATE は小数（0.035 = 3.5%）
                "rate_pct": round((_to_float(_field(children, "rate", "interestrate")) or 0.0) * 100, 6),
                "maturity": _parse_date(
                    _field(children, "maturitydate", "maturity_date", "maturity")
                ),
                "buy_price": _positive(_field(children, "buyprice", "buy")),
                "sell_price": _positive(_field(children, "sellprice", "sell")),
                "end_of_day_price": _positive(
                    _field(children, "endofdayprice", "endofday", "eodprice", "eod")
                ),
            }
        )
    return records


def _to_float(value: str | None) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value.replace("%", ""))
    except ValueError:
        return None


def _positive(value: str | None) -> float | None:
    number = _to_float(value)
    return number if number is not None and number > 0 else None


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(value.strip()[:10], fmt).date()
        except ValueError:
            continue
    return None


def fetch_par_curve(year: int) -> dict[date, list[tuple[float, float]]]:
    """パーイールドカーブ CSV を {日付: [(年数, 利回り%)]} で返す。"""
    opener = _opener()
    text = opener.open(PAR_CURVE_CSV_URL.format(year=year), timeout=60).read().decode(
        "utf-8", "replace"
    )
    return parse_par_curve_csv(text)


def parse_par_curve_csv(text: str) -> dict[date, list[tuple[float, float]]]:
    curves: dict[date, list[tuple[float, float]]] = {}
    for row in csv.DictReader(io.StringIO(text)):
        day = _parse_date(row.get("Date"))
        if day is None:
            continue
        points = []
        for column, years in PAR_CURVE_COLUMNS.items():
            value = _to_float(row.get(column))
            if value is not None:
                points.append((years, value))
        if points:
            curves[day] = sorted(points)
    return curves


def interpolate_yield(points: list[tuple[float, float]], years: float) -> float:
    """パーイールド（%）を年数で線形補間する。範囲外は端点で平坦。"""
    if years <= points[0][0]:
        return points[0][1]
    if years >= points[-1][0]:
        return points[-1][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x0 <= years <= x1:
            return y0 + (y1 - y0) * (years - x0) / (x1 - x0)
    raise AssertionError("unreachable")


def next_business_day(day: date) -> date:
    """翌営業日（土日を除く。米国の祝日は考慮しない近似）。"""
    result = day + timedelta(days=1)
    while result.weekday() >= 5:
        result += timedelta(days=1)
    return result


def classify(security_type: str) -> tuple[str, str]:
    """(kind, yield_kind) を返す。"""
    text = security_type.upper()
    if "TIPS" in text:
        return "tips", "real"
    if "FRN" in text or "FLOATING" in text:
        return "frn", "floating"
    if "BILL" in text:
        return "bill", "discount"
    return "coupon", "nominal"


def build_items(
    records: list[dict],
    price_date: date,
    par_curve: list[tuple[float, float]] | None,
) -> list[dict]:
    settlement = next_business_day(price_date)
    items = []
    for record in records:
        maturity = record["maturity"]
        price = record["end_of_day_price"]
        if maturity is None or maturity <= settlement or price is None:
            continue
        kind, yield_kind = classify(record["security_type"])
        coupon_pct = record["rate_pct"] or 0.0
        item = {
            "id": record["cusip"],
            "kind": kind,
            "security_type": record["security_type"],
            "coupon_rate_pct": round(coupon_pct, 4),
            "maturity": maturity.isoformat(),
            "remaining_years": round((maturity - settlement).days / 365.25, 3),
            "price": round(price, 6),
            "buy_price": record["buy_price"],
            "sell_price": record["sell_price"],
            "end_of_day_price": round(price, 6),
            "price_basis": "fedinvest_end_of_day",
            "yield_kind": yield_kind,
            "ytm_pct": None,
            "accrued_interest": None,
            "macaulay_duration": None,
            "modified_duration": None,
            "convexity": None,
        }
        if kind in ("coupon", "tips"):
            ytm, macaulay, modified = durations_from_clean_price(
                settlement, maturity, coupon_pct / 100.0, price
            )
            item["ytm_pct"] = round(ytm * 100, 4)
            item["accrued_interest"] = round(
                accrued_interest(settlement, maturity, coupon_pct / 100.0), 6
            )
            item["macaulay_duration"] = round(macaulay, 4)
            item["modified_duration"] = round(modified, 4)
            item["convexity"] = round(
                convexity(settlement, maturity, coupon_pct / 100.0, ytm), 4
            )
        elif kind == "bill":
            ytm = yield_from_price(settlement, maturity, 0.0, price, kind="strip")
            item["ytm_pct"] = round(ytm * 100, 4)
            item["macaulay_duration"] = item["remaining_years"]
            item["modified_duration"] = round(
                item["remaining_years"] / (1 + ytm / 2), 4
            )
        items.append(item)

    if par_curve:
        for years in STRIP_TENORS_YEARS:
            maturity = date(
                settlement.year + years, settlement.month, min(settlement.day, 28)
            )
            ytm_pct = interpolate_yield(par_curve, float(years))
            price = price_from_yield(
                settlement, maturity, 0.0, ytm_pct / 100.0, kind="strip"
            )
            items.append(
                {
                    "id": f"strip-{years}y-theoretical",
                    "kind": "strip",
                    "security_type": "STRIPS (theoretical)",
                    "coupon_rate_pct": 0.0,
                    "maturity": maturity.isoformat(),
                    "remaining_years": float(years),
                    "price": round(price, 6),
                    "buy_price": None,
                    "sell_price": None,
                    "end_of_day_price": None,
                    "price_basis": "theoretical_par_curve",
                    "yield_kind": "nominal",
                    "ytm_pct": round(ytm_pct, 4),
                    "accrued_interest": 0.0,
                    "macaulay_duration": float(years),
                    "modified_duration": round(years / (1 + ytm_pct / 200), 4),
                    "convexity": None,
                }
            )
    items.sort(key=lambda it: (it["remaining_years"], it["id"]))
    return items


def fetch_usdjpy_ecb() -> dict | None:
    """ECB 日次参照レートからドル円（クロスレート）を取得する。失敗時は None。"""
    try:
        request = urllib.request.Request(ECB_FX_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=30) as response:
            root = ET.fromstring(response.read())
    except Exception:
        return None
    rates: dict[str, float] = {}
    fx_date = None
    for element in root.iter():
        if _localname(element.tag) != "cube":
            continue
        if "time" in element.attrib:
            fx_date = element.attrib["time"]
        currency = element.attrib.get("currency")
        rate = element.attrib.get("rate")
        if currency and rate:
            rates[currency] = float(rate)
    if fx_date is None or "USD" not in rates or "JPY" not in rates:
        return None
    return {
        "usdjpy": round(rates["JPY"] / rates["USD"], 4),
        "date": fx_date,
        "source": "ECB euro foreign exchange reference rates (EUR/JPY / EUR/USD)",
    }


def find_latest_price_date(today: date, max_lookback: int = 10) -> tuple[date, list[dict]]:
    """End of Day 価格が揃った直近の営業日を探す。"""
    for offset in range(max_lookback + 1):
        candidate = today - timedelta(days=offset)
        if candidate.weekday() >= 5:
            continue
        records = parse_fedinvest_xml(fetch_fedinvest_xml(candidate))
        priced = [r for r in records if r["end_of_day_price"]]
        if len(priced) >= 100:
            return candidate, records
    raise RuntimeError("no FedInvest price file with end-of-day prices found")


def main() -> None:
    today_us = datetime.now(ZoneInfo("America/New_York")).date()
    price_date, records = find_latest_price_date(today_us)
    curves = fetch_par_curve(price_date.year)
    curve_date = max((d for d in curves if d <= price_date), default=None)
    par_curve = curves.get(curve_date) if curve_date else None

    items = build_items(records, price_date, par_curve)
    fx = fetch_usdjpy_ecb()
    if fx is None and OUTPUT_PATH.exists():
        # 取得失敗時は前回値を残す（日付で古さが分かる）
        fx = json.loads(OUTPUT_PATH.read_text(encoding="utf-8")).get("fx")
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "price_date": price_date.isoformat(),
        "settlement_date": next_business_day(price_date).isoformat(),
        "par_curve_date": curve_date.isoformat() if curve_date else None,
        "source": (
            "FedInvest Historical Prices (Bureau of the Fiscal Service, "
            "TreasuryDirect) end-of-day clean prices; STRIPS rows are "
            "theoretical prices from the Daily Treasury Par Yield Curve Rates "
            "(U.S. Department of the Treasury). FedInvest prices are reference "
            "prices for market-based Treasury special securities, not broker "
            "offer prices."
        ),
        "sample": False,
        "fx": fx,
        "items": items,
    }
    if OUTPUT_PATH.exists():
        existing = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        if (
            existing.get("price_date") == payload["price_date"]
            and existing.get("items") == payload["items"]
            and existing.get("fx") == payload["fx"]
        ):
            print(f"price_date={price_date} no change")
            return
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(
        f"price_date={price_date} items={len(items)} "
        f"fedinvest={sum(1 for i in items if i['price_basis'] == 'fedinvest_end_of_day')} "
        f"strip_theoretical={sum(1 for i in items if i['kind'] == 'strip')}"
    )


if __name__ == "__main__":
    main()
