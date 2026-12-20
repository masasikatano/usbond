"""汎用的な債券計算。

前提（骨格段階の近似）:
- 利払いは年2回、償還日から6か月刻みで遡って生成する。
- 割引は半年複利。経過利子は日数按分の近似。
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
