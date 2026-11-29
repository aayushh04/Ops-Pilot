"""Renewals & maturities: remind at the configured days before (30 / 7 / 1).

A product due in 3 days is in the "7-day" reminder stage (the smallest threshold that is
still >= days left), so a reminder raised for the first time on that day still happens.
NPS Tier I must receive a minimum contribution each financial year to stay active.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from opspilot.core.config import rule


def reminder_stage(today: date, due: date) -> int | None:
    days_left = (due - today).days
    if days_left < 0:
        return None
    for t in sorted(int(x) for x in rule("renewals.remind_days_before")):
        if days_left <= t:
            return t
    return None


def stage_severity(stage: int) -> str:
    return {1: "high", 7: "warning"}.get(stage, "info")


def nps_shortfall(contributed_this_year: Decimal) -> Decimal:
    minimum = Decimal(str(rule("renewals.nps_tier1_min_annual_contribution")))
    return max(Decimal(0), minimum - Decimal(contributed_this_year))
