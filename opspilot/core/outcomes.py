"""Outcome tracking.

After the simulated date advances, each module looks at its earlier open alerts and
records what actually happened (e.g. "SIP saved": the next debit after a bounce
alert succeeded). Outcomes power the month-to-date KPI tiles on the Daily Ops Brief.
Modules register a checker with `register_checker`; the daily job calls them all.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from opspilot.core import audit
from opspilot.core.formatting import now_ist
from opspilot.core.models import Alert, Outcome

OUTCOME_TYPES = (
    "sip_saved", "sip_cancelled", "shortfall_resolved", "ipo_completed", "ipo_missed",
    "ticket_within_sla", "ticket_breached", "renewal_done",
)

# Outcomes that close the alert as "resolved" (the good result happened)
RESOLVING = {"sip_saved", "shortfall_resolved", "ipo_completed", "ticket_within_sla",
             "renewal_done"}

OutcomeChecker = Callable[[Session, date], int]
_CHECKERS: dict[str, OutcomeChecker] = {}


def register_checker(module: str, fn: OutcomeChecker) -> None:
    _CHECKERS[module] = fn


def checkers() -> dict[str, OutcomeChecker]:
    return dict(_CHECKERS)


def has_outcome(session: Session, alert_id: int) -> bool:
    return session.execute(
        select(func.count()).select_from(Outcome).where(Outcome.alert_id == alert_id)
    ).scalar_one() > 0


def record_outcome(
    session: Session,
    alert: Alert,
    outcome_type: str,
    for_date: date,
    value: Decimal | None = None,
) -> Outcome | None:
    """Record one outcome per alert (idempotent) and close the alert."""
    if outcome_type not in OUTCOME_TYPES:
        raise ValueError(f"unknown outcome type {outcome_type}")
    if has_outcome(session, alert.alert_id):
        return None
    row = Outcome(alert_id=alert.alert_id, outcome_type=outcome_type, value=value,
                  recorded_at=now_ist(), recorded_for_date=for_date)
    session.add(row)
    before = alert.status
    alert.status = "resolved" if outcome_type in RESOLVING else "actioned"
    alert.resolved_at = now_ist()
    session.flush()
    audit.log(session, "outcome_recorded", None, "alert", alert.alert_id,
              before={"status": before},
              after={"outcome": outcome_type, "value": value, "status": alert.status})
    return row


def month_to_date(session: Session, today: date) -> dict[str, dict[str, Decimal | int]]:
    """Counts and summed values per outcome type, from the 1st of the month to today."""
    start = today.replace(day=1)
    rows = session.execute(
        select(Outcome.outcome_type, func.count(), func.coalesce(func.sum(Outcome.value), 0))
        .where(Outcome.recorded_for_date >= start, Outcome.recorded_for_date <= today)
        .group_by(Outcome.outcome_type)
    ).all()
    out: dict[str, dict[str, Decimal | int]] = {t: {"count": 0, "value": Decimal(0)}
                                                for t in OUTCOME_TYPES}
    for t, n, v in rows:
        out[t] = {"count": int(n), "value": Decimal(str(v))}
    return out
