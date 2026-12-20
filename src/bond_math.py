"""汎用的な債券計算。

前提:
- 利払いは年2回、償還日から6か月刻みで遡って生成する。
- 割引は半年複利。クリーンプライス計算は米国債の慣行
  （actual/actual、次回利払いまでの端数期間を指数に含める）に従う。
- 証券会社固有の手数料・為替・税金は含めない。
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class CashFlow:
    when: date
    amount: float  # 額面100あたり


def _add_months(d: date, months: int) -> date:
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def coupon_dates(settlement: date, maturity: date, frequency: int = 2) -> list[date]:
    """settlement より後、maturity 以下の利払日を昇順で返す。"""
    step = 12 // frequency
    dates = []
    d = maturity
    while d > settlement:
        dates.append(d)
        d = _add_months(d, -step)
    return sorted(dates)


def cashflows(
    settlement: date,
    maturity: date,
    coupon_rate: float,
    *,
    kind: str = "coupon",
    face: float = 100.0,
    frequency: int = 2,
) -> list[CashFlow]:
    """額面 face あたりのキャッシュフロー列。kind は coupon / strip。"""
    if kind == "strip":
        return [CashFlow(maturity, face)]
    if kind != "coupon":
        raise ValueError(f"unknown kind: {kind}")
    coupon = face * coupon_rate / frequency
    flows = [CashFlow(d, coupon) for d in coupon_dates(settlement, maturity, frequency)]
    if flows:
        last = flows[-1]
        flows[-1] = CashFlow(last.when, last.amount + face)
    else:
        flows = [CashFlow(maturity, face)]
    return flows


def _years(settlement: date, when: date) -> float:
    return (when - settlement).days / 365.25


def price_from_yield(
    settlement: date,
    maturity: date,
    coupon_rate: float,
    ytm: float,
    *,
    kind: str = "coupon",
    frequency: int = 2,
) -> float:
    """半年複利の満期利回り ytm（年率・小数）から単価（額面100あたり）を返す。"""
    total = 0.0
    for cf in cashflows(settlement, maturity, coupon_rate, kind=kind, frequency=frequency):
        periods = _years(settlement, cf.when) * frequency
        total += cf.amount / (1.0 + ytm / frequency) ** periods
    return total


def yield_from_price(
    settlement: date,
    maturity: date,
    coupon_rate: float,
    price: float,
    *,
    kind: str = "coupon",
    frequency: int = 2,
) -> float:
    """単価から満期利回り（年率・小数）を二分法で求める。"""
    lo, hi = -0.05, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        p = price_from_yield(settlement, maturity, coupon_rate, mid, kind=kind, frequency=frequency)
        if p > price:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def durations(
    settlement: date,
    maturity: date,
    coupon_rate: float,
    ytm: float,
    *,
    kind: str = "coupon",
    frequency: int = 2,
) -> tuple[float, float]:
    """(マコーレー・デュレーション年, 修正デュレーション) を返す。"""
    price = price_from_yield(settlement, maturity, coupon_rate, ytm, kind=kind, frequency=frequency)
    weighted = 0.0
    for cf in cashflows(settlement, maturity, coupon_rate, kind=kind, frequency=frequency):
        t = _years(settlement, cf.when)
        pv = cf.amount / (1.0 + ytm / frequency) ** (t * frequency)
        weighted += t * pv
    macaulay = weighted / price
    modified = macaulay / (1.0 + ytm / frequency)
    return macaulay, modified


def convexity(
    settlement: date,
    maturity: date,
    coupon_rate: float,
    ytm: float,
    *,
    kind: str = "coupon",
    frequency: int = 2,
    bump: float = 0.001,
) -> float:
    """価格の数値微分によるコンベクシティ近似。"""
    p0 = price_from_yield(settlement, maturity, coupon_rate, ytm, kind=kind, frequency=frequency)
    p_up = price_from_yield(settlement, maturity, coupon_rate, ytm + bump, kind=kind, frequency=frequency)
    p_dn = price_from_yield(settlement, maturity, coupon_rate, ytm - bump, kind=kind, frequency=frequency)
    return (p_up + p_dn - 2 * p0) / (p0 * bump * bump)


def _coupon_schedule(settlement: date, maturity: date, frequency: int = 2):
    """(前回利払日, 次回以降の利払日リスト, 端数期間 w) を返す。

    w は次回利払いまでの日数を利払い期間の日数で割った値（0 < w <= 1）。
    """
    dates = coupon_dates(settlement, maturity, frequency)
    if not dates:
        raise ValueError("maturity must be after settlement")
    step = 12 // frequency
    prev = _add_months(dates[0], -step)
    period_days = (dates[0] - prev).days
    w = (dates[0] - settlement).days / period_days
    return prev, dates, w


def accrued_interest(
    settlement: date,
    maturity: date,
    coupon_rate: float,
    *,
    face: float = 100.0,
    frequency: int = 2,
) -> float:
    """経過利子（額面 face あたり、actual/actual）。"""
    prev, dates, _ = _coupon_schedule(settlement, maturity, frequency)
    period_days = (dates[0] - prev).days
    accrued_days = (settlement - prev).days
    return face * coupon_rate / frequency * accrued_days / period_days


def clean_price_from_yield(
    settlement: date,
    maturity: date,
    coupon_rate: float,
    ytm: float,
    *,
    face: float = 100.0,
    frequency: int = 2,
) -> float:
    """満期利回り（年率・小数、半年複利）からクリーンプライスを返す。"""
    _, dates, w = _coupon_schedule(settlement, maturity, frequency)
    coupon = face * coupon_rate / frequency
    dirty = 0.0
    for i, d in enumerate(dates):
        amount = coupon + (face if d == maturity else 0.0)
        dirty += amount / (1.0 + ytm / frequency) ** (w + i)
    return dirty - accrued_interest(settlement, maturity, coupon_rate, face=face, frequency=frequency)


def yield_from_clean_price(
    settlement: date,
    maturity: date,
    coupon_rate: float,
    clean_price: float,
    *,
    face: float = 100.0,
    frequency: int = 2,
) -> float:
    """クリーンプライスから満期利回り（年率・小数）を二分法で求める。"""
    lo, hi = -0.05, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if clean_price_from_yield(settlement, maturity, coupon_rate, mid, face=face, frequency=frequency) > clean_price:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def durations_from_clean_price(
    settlement: date,
    maturity: date,
    coupon_rate: float,
    clean_price: float,
    *,
    face: float = 100.0,
    frequency: int = 2,
) -> tuple[float, float, float]:
    """(満期利回り, マコーレー・デュレーション年, 修正デュレーション) を返す。"""
    ytm = yield_from_clean_price(settlement, maturity, coupon_rate, clean_price, face=face, frequency=frequency)
    _, dates, w = _coupon_schedule(settlement, maturity, frequency)
    coupon = face * coupon_rate / frequency
    dirty = clean_price + accrued_interest(settlement, maturity, coupon_rate, face=face, frequency=frequency)
    weighted = 0.0
    for i, d in enumerate(dates):
        amount = coupon + (face if d == maturity else 0.0)
        t = (w + i) / frequency
        weighted += t * amount / (1.0 + ytm / frequency) ** (w + i)
    macaulay = weighted / dirty
    modified = macaulay / (1.0 + ytm / frequency)
    return ytm, macaulay, modified
