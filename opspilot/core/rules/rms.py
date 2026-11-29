"""RMS & margin rules (pure functions). Values from rules.yaml `margin`.

How margin and the shortfall penalty work (demo values)
- Peak margin: the clearing corporation takes at least 4 random intraday snapshots of the
  margin each client needs; the client must have covered the HIGHEST of them.
- Usable margin: cash plus pledged collateral after haircut, BUT at least half of the margin
  must be cash. So usable = min(cash + collateral, 2 x cash). With ₹60,000 cash and ₹1,50,000
  collateral, only ₹1,20,000 counts (twice the cash).
- Shortfall = max(0, peak required - usable). The exchange penalises the broker, and the broker
  passes it to the client:
    * 0.5% of the shortfall if it is below ₹1 lakh AND below 10% of the required margin,
    * otherwise 1%,
    * 5% for every day beyond the 3rd consecutive shortfall day, or beyond the 5th shortfall
      day in a month,
    * plus 18% GST on the penalty.
  Example (Amit): short ₹4,500 of ₹1,85,000 = 2.43% -> 0.5% -> ₹22.50 + GST ₹4.05 = ₹26.55.
- Big-move exemption: if Nifty moved 3% or more close-to-close on day T, a shortfall that
  arose on T is penalised only if it is still there on T+2.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from opspilot.core.config import rule
from opspilot.core.formatting import money

ZERO = Decimal("0")


def D(x) -> Decimal:  # noqa: ANN001, N802
    return x if isinstance(x, Decimal) else Decimal(str(x))


def peak_margin(required_snapshots: list[Decimal]) -> Decimal:
    return max((D(x) for x in required_snapshots), default=ZERO)


def usable_margin(cash: Decimal, collateral_post_haircut: Decimal) -> Decimal:
    """50% cash rule: collateral can at most match the cash."""
    cash, coll = D(cash), D(collateral_post_haircut)
    cash_share = D(rule("margin.cash_component_min_pct")) / 100  # 0.5
    return min(cash + coll, cash / cash_share)


def shortfall(peak_required: Decimal, usable: Decimal) -> Decimal:
    return max(ZERO, D(peak_required) - D(usable))


@dataclass(frozen=True)
class Penalty:
    shortfall: Decimal
    required: Decimal
    shortfall_pct: Decimal
    rate_pct: Decimal
    rate_reason: str
    penalty: Decimal
    gst: Decimal
    total: Decimal
    exempt: bool = False


def penalty_rate(short: Decimal, required: Decimal, consecutive_days: int,
                 days_in_month: int) -> tuple[Decimal, str]:
    p = rule("margin.penalty")
    if consecutive_days > int(p["escalate_after_consecutive_days"]):
        return D(p["escalated_rate_pct"]), f"day {consecutive_days} in a row (beyond the " \
            f"{p['escalate_after_consecutive_days']}rd consecutive day)"
    if days_in_month > int(p["escalate_after_days_in_month"]):
        return D(p["escalated_rate_pct"]), f"shortfall day {days_in_month} this month " \
            f"(beyond the {p['escalate_after_days_in_month']}th)"
    pct = short / required * 100 if required else Decimal(100)
    if short < D(p["small_shortfall_max_amount"]) and pct < D(p["small_shortfall_max_pct"]):
        return D(p["small_rate_pct"]), "below ₹1 lakh and below 10% of required margin"
    return D(p["large_rate_pct"]), "₹1 lakh or more, or 10% or more of required margin"


def penalty(short: Decimal, required: Decimal, consecutive_days: int = 1,
            days_in_month: int = 1, exempt: bool = False) -> Penalty:
    """Estimated exchange penalty (passed to the client) including GST."""
    short, required = D(short), D(required)
    pct = (short / required * 100).quantize(Decimal("0.01")) if required else Decimal("100")
    if short <= 0:
        return Penalty(ZERO, required, ZERO, ZERO, "no shortfall", ZERO, ZERO, ZERO)
    rate, reason = penalty_rate(short, required, consecutive_days, days_in_month)
    if exempt:
        return Penalty(short, required, pct, ZERO, "big-move exemption (unless it continues to "
                       "T+2)", ZERO, ZERO, ZERO, exempt=True)
    pen = money(short * rate / 100)
    gst = money(pen * D(rule("margin.penalty.gst_pct")) / 100)
    return Penalty(short, required, pct, rate, reason, pen, gst, pen + gst)


def consecutive_shortfall_days(short_by_day: list[tuple[date, bool]]) -> int:
    """Shortfall days in a row ending on the last day (trading days only in the input)."""
    n = 0
    for _, short in sorted(short_by_day, reverse=True):
        if not short:
            break
        n += 1
    return n


def big_move_days(closes: list[tuple[date, Decimal]]) -> set[date]:
    """Trading days on which the index moved >= big_move_index_pct close-to-close."""
    limit = D(rule("margin.penalty.big_move_index_pct"))
    out = set()
    ordered = sorted(closes)
    for (_, prev), (d, cur) in zip(ordered, ordered[1:], strict=False):
        if abs(D(cur) / D(prev) - 1) * 100 >= limit:
            out.add(d)
    return out


def big_move_exempt(day: date, shortfall_start: date, trading_days: list[date],
                    big_moves: set[date]) -> bool:
    """Exempt if the shortfall began on a big-move day T and `day` is T or T+1.

    From T+2 onwards the shortfall is penalised normally.
    """
    if shortfall_start not in big_moves:
        return False
    days = sorted(d for d in trading_days if d >= shortfall_start)
    return day in days[:2]


def squareoff_priority(shortfall_pct: Decimal, consecutive_days: int,
                       mtm_last3: Decimal, required: Decimal) -> int:
    """0-100 score for which shortfall to chase (or square off) first.

    - up to 50 points for the size of the shortfall (50% of required margin or more = 50)
    - up to 30 points for persistence (10 per consecutive day)
    - up to 20 points for a losing MTM trend (3-day MTM loss as % of required, x2)
    """
    size = min(Decimal(50), D(shortfall_pct))
    persist = min(30, 10 * consecutive_days)
    trend = ZERO
    if mtm_last3 < 0 and required:
        trend = min(Decimal(20), -D(mtm_last3) / D(required) * 100 * 2)
    return int(min(Decimal(100), size + persist + trend).quantize(Decimal("1")))


def mtm_loss_urgent(mtm_today: Decimal, usable: Decimal) -> bool:
    """Urgent if today's MTM loss eats >= 80% of the client's usable margin."""
    limit = D(rule("margin.urgent_mtm_loss_pct_of_margin"))
    return mtm_today < 0 and usable > 0 and -D(mtm_today) / D(usable) * 100 >= limit


def expiry_stage(today: date, expiry: date) -> str | None:
    """Physical-settlement warning stage for a stock future: 'week' (same Mon-Fri week as
    expiry), 'month' (expires this calendar month) or None."""
    if today > expiry:
        return None
    if today.isocalendar()[:2] == expiry.isocalendar()[:2]:
        return "week"
    if (today.year, today.month) == (expiry.year, expiry.month):
        return "month"
    return None
