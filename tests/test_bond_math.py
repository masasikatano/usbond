from datetime import date

from src.bond_math import convexity, durations, price_from_yield, yield_from_price

SETTLE = date(2026, 12, 15)


def test_strip_price():
    price = price_from_yield(SETTLE, date(2036, 12, 15), 0.0, 0.045, kind="strip")
    assert 63.0 < price < 66.0


def test_yield_roundtrip():
    maturity = date(2036, 12, 15)
    price = price_from_yield(SETTLE, maturity, 0.045, 0.0479)
    ytm = yield_from_price(SETTLE, maturity, 0.045, price)
    assert abs(ytm - 0.0479) < 1e-6


def test_strip_duration_longer_than_coupon():
    maturity = date(2036, 12, 15)
    _, coupon_mod = durations(SETTLE, maturity, 0.045, 0.045)
    _, strip_mod = durations(SETTLE, maturity, 0.0, 0.045, kind="strip")
    assert strip_mod > coupon_mod


def test_convexity_positive():
    assert convexity(SETTLE, date(2036, 12, 15), 0.045, 0.045) > 0
