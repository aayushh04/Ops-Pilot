"""Partner (authorised person) rules.

Monthly payout: the partner earns a revenue share of the gross brokerage their clients
generated; the broker deducts TDS on commission before paying.
    Lucknow Wealth Point, Nov 2026: ₹1,20,000 x 60% = ₹72,000; TDS 2% = ₹1,440; net ₹70,560.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from opspilot.core.config import rule
from opspilot.core.formatting import money


@dataclass(frozen=True)
class PartnerPayout:
    gross_brokerage: Decimal
    share_pct: Decimal
    share_amount: Decimal
    tds_pct: Decimal
    tds: Decimal
    net: Decimal


def payout(gross_brokerage: Decimal, share_pct: Decimal) -> PartnerPayout:
    tds_pct = Decimal(str(rule("partners.tds_on_commission_pct")))
    share = money(Decimal(gross_brokerage) * Decimal(share_pct) / 100)
    tds = money(share * tds_pct / 100)
    return PartnerPayout(money(gross_brokerage), Decimal(share_pct), share, tds_pct, tds, share - tds)


def falling_activity(last_month: Decimal, prior_months: list[Decimal]) -> bool:
    """Brokerage last month below 60% of the average of the months before."""
    if not prior_months:
        return False
    avg = sum(prior_months, Decimal(0)) / len(prior_months)
    if avg < Decimal(str(rule("partners.falling_activity_min_avg"))):
        return False  # too small for month-to-month noise to mean anything
    return last_month < avg * Decimal(str(rule("partners.falling_activity_ratio")))
