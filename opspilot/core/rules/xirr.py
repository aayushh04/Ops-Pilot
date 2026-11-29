"""XIRR: the annualised return of a series of dated cash flows.

Why XIRR and not simple return? A SIP invests a little every month, so each rupee has been
invested for a different length of time. XIRR finds the single yearly rate r that makes the
present value of all cash flows zero:

    sum( CF_i / (1 + r) ** (days_i / 365) ) = 0

Investments are negative cash flows, redemptions and today's value are positive. There is no
formula for r, so we solve numerically: Newton's method (fast) and, if it fails to converge,
bisection (slow but guaranteed once the root is bracketed).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal


def _npv(rate: float, flows: Sequence[tuple[float, float]]) -> float:
    return sum(cf / (1 + rate) ** t for t, cf in flows)


def _dnpv(rate: float, flows: Sequence[tuple[float, float]]) -> float:
    return sum(-t * cf / (1 + rate) ** (t + 1) for t, cf in flows)


def xirr(cashflows: Sequence[tuple[date, float | Decimal]], guess: float = 0.1,
         tol: float = 1e-9, max_iter: int = 100) -> float | None:
    """Return the annualised rate (0.12 = 12%), or None if it cannot be computed."""
    cfs = [(d, float(a)) for d, a in cashflows if float(a) != 0]
    if len(cfs) < 2 or not (any(a < 0 for _, a in cfs) and any(a > 0 for _, a in cfs)):
        return None
    t0 = min(d for d, _ in cfs)
    flows = [((d - t0).days / 365.0, a) for d, a in cfs]

    rate = guess
    for _ in range(max_iter):  # Newton's method
        if rate <= -0.999999:
            break
        f, df = _npv(rate, flows), _dnpv(rate, flows)
        if df == 0:
            break
        new = rate - f / df
        if abs(new - rate) < tol:
            return new if new > -1 else None
        rate = new

    lo, hi = -0.9999, 10.0  # bisection fallback
    f_lo, f_hi = _npv(lo, flows), _npv(hi, flows)
    if f_lo * f_hi > 0:
        return None
    for _ in range(500):
        mid = (lo + hi) / 2
        f_mid = _npv(mid, flows)
        if abs(f_mid) < 1e-7 or (hi - lo) / 2 < tol:
            return mid
        if f_lo * f_mid < 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2
