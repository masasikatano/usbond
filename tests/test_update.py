from datetime import date

from src.bond_math import accrued_interest, clean_price_from_yield, yield_from_clean_price
from src.update import build_items, interpolate_yield, parse_fedinvest_xml, parse_par_curve_csv

XML = b"""<?xml version="1.0"?>
<FedInvestPrices>
  <Price>
    <CUSIP>91282CPP0</CUSIP>
    <SecurityType>MARKET BASED NOTE</SecurityType>
    <Rate>0.035</Rate>
    <MaturityDate>2028-12-15</MaturityDate>
    <BuyPrice>97.546875</BuyPrice>
    <SellPrice>97.53125</SellPrice>
    <EndOfDayPrice>97.53125</EndOfDayPrice>
  </Price>
  <Price>
    <CUSIP>912797WG8</CUSIP>
    <SecurityType>MARKET BASED BILL</SecurityType>
    <Rate>0.0</Rate>
    <MaturityDate>2027-03-18</MaturityDate>
    <BuyPrice>0.0</BuyPrice>
    <SellPrice>98.9</SellPrice>
    <EndOfDayPrice>98.91</EndOfDayPrice>
  </Price>
</FedInvestPrices>
"""


def test_parse_fedinvest_xml_rate_is_fraction():
    records = parse_fedinvest_xml(XML)
    assert len(records) == 2
    assert records[0]["rate_pct"] == 3.5
    assert records[0]["end_of_day_price"] == 97.53125
    assert records[1]["buy_price"] is None


def test_build_items_yield_matches_par_curve_level():
    records = parse_fedinvest_xml(XML)
    items = build_items(records, date(2026, 12, 17), [(1.0, 4.73), (2.0, 4.81), (30.0, 5.38)])
    note = next(i for i in items if i["id"] == "91282CPP0")
    assert 4.7 < note["ytm_pct"] < 4.9
    assert note["price_basis"] == "fedinvest_end_of_day"
    strips = [i for i in items if i["kind"] == "strip"]
    assert strips and all(i["price_basis"] == "theoretical_par_curve" for i in strips)


def test_par_curve_parse_and_interpolate():
    curves = parse_par_curve_csv("Date,1 Mo,2 Yr,10 Yr\n12/17/2026,4.31,4.81,4.99\n")
    points = curves[date(2026, 12, 17)]
    assert interpolate_yield(points, 2.0) == 4.81
    assert 4.81 < interpolate_yield(points, 5.0) < 4.99


def test_clean_price_par_on_coupon_date():
    settle = date(2026, 12, 15)
    price = clean_price_from_yield(settle, date(2036, 12, 15), 0.045, 0.045)
    assert abs(price - 100.0) < 1e-9
    assert accrued_interest(settle, date(2036, 12, 15), 0.045) == 0.0


def test_clean_price_yield_roundtrip_mid_period():
    settle = date(2026, 12, 18)
    price = clean_price_from_yield(settle, date(2036, 11, 15), 0.05, 0.0498)
    ytm = yield_from_clean_price(settle, date(2036, 11, 15), 0.05, price)
    assert abs(ytm - 0.0498) < 1e-9


def test_fetch_usdjpy_ecb_parse(monkeypatch):
    from src import update

    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01"
      xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">
      <Cube><Cube time="2026-12-18">
        <Cube currency="USD" rate="1.0704"/>
        <Cube currency="JPY" rate="172.87"/>
      </Cube></Cube>
    </gesmes:Envelope>"""

    class FakeResponse:
        def read(self):
            return xml

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(update.urllib.request, "urlopen", lambda *a, **k: FakeResponse())
    fx = update.fetch_usdjpy_ecb()
    assert fx["date"] == "2026-12-18"
    assert abs(fx["usdjpy"] - 172.87 / 1.0704) < 0.001
