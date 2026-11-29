"""MF & SIP desk rules (pure functions).

Why failed SIP debits matter
- A SIP is a standing auto-debit mandate. If the client's bank balance is short on the debit
  date, the instalment "bounces": no units are bought and the bank may charge a fee.
- Most AMCs cancel a SIP after a run of consecutive failures (rules.yaml: 3). For the client
  that breaks a long-term saving habit; for the distributor the future instalments, and the
  trail commission on them, are lost.
- So: 1 failure -> a gentle reminder; 2 in a row -> high priority ("one more failure cancels");
  3 -> cancelled, and the RM should call about restarting.
- A failure on the *first* instalment of a new SIP usually means the mandate was never set up.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from opspilot.core.config import rule
from opspilot.core.rules.tax import add_months

REASON_TEXT = {
    "insufficient_funds": "because of low balance",
    "mandate_expired": "because the bank auto-debit mandate is not active",
    "account_closed": "because the linked bank account appears to be closed",
    "technical": "because of a technical issue at the bank",
}


@dataclass(frozen=True)
class Debit:
    due_date: date
    status: str  # success|failed
    failure_reason: str | None = None


def consecutive_failures(debits: list[Debit]) -> int:
    """Count failed debits at the end of the (date-ordered) history."""
    n = 0
    for d in sorted(debits, key=lambda x: x.due_date, reverse=True):
        if d.status != "failed":
            break
        n += 1
    return n


@dataclass(frozen=True)
class BounceAssessment:
    alert_type: str  # sip_bounce_warning|sip_bounce_high|sip_cancelled|sip_first_debit_failed
    severity: str
    consecutive: int
    remaining_before_cancel: int


def assess_bounce(debits: list[Debit], is_first_debit: bool) -> BounceAssessment | None:
    """Classify the latest debit if it failed. None if the latest debit succeeded."""
    if not debits:
        return None
    consec = consecutive_failures(debits)
    if consec == 0:
        return None
    cancel_at = int(rule("sip.consecutive_failures_to_cancel"))
    high_at = int(rule("sip.high_priority_at_consecutive_failures"))
    remaining = max(0, cancel_at - consec)
    if consec >= cancel_at:
        return BounceAssessment("sip_cancelled", "high", consec, 0)
    if is_first_debit:
        return BounceAssessment("sip_first_debit_failed", "high", consec, remaining)
    if consec >= high_at:
        return BounceAssessment("sip_bounce_high", "high", consec, remaining)
    return BounceAssessment("sip_bounce_warning", "warning", consec, remaining)


def next_due_date(due: date, sip_day: int) -> date:
    """The next monthly instalment date after `due`."""
    return add_months(due, 1).replace(day=min(sip_day, 28))


def ending_soon(end_date: date, today: date, days: int | None = None) -> bool:
    days = int(rule("sip.ending_soon_days")) if days is None else days
    return today < end_date <= today + timedelta(days=days)


def elss_unlock_date(instalment_date: date) -> date:
    """Each ELSS instalment is locked in for 3 years from its own purchase date."""
    return add_months(instalment_date, 12 * int(rule("tax.elss_lock_in_years")))


def yearly_ter_cost(value: Decimal, ter_pct: Decimal) -> Decimal:
    """Approximate yearly cost of a fund's expense ratio on the current value."""
    return (value * ter_pct / 100).quantize(Decimal("0.01"))


ORDINAL = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth"}
