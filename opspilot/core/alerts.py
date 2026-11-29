"""Alert framework.

Each module's daily check returns `AlertIn` objects. They are stored once per
(module, alert_type, entity_type, entity_id, date): running the job twice for the
same date never creates duplicates.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from opspilot.core import audit
from opspilot.core.formatting import now_ist
from opspilot.core.models import Alert
from opspilot.core.roles import DemoUser
from opspilot.core.schemas import AlertIn

ALERT_STATUSES = ("open", "actioned", "resolved", "dismissed")


def find_existing(session: Session, a: AlertIn, for_date: date) -> Alert | None:
    q = select(Alert).where(
        Alert.module == a.module,
        Alert.alert_type == a.alert_type,
        Alert.entity_type == a.entity_type,
        Alert.entity_id == a.entity_id,
    )
    if not a.once:
        q = q.where(Alert.created_for_date == for_date)
    return session.execute(q.order_by(Alert.alert_id).limit(1)).scalar_one_or_none()


def raise_alerts(
    session: Session, alerts: list[AlertIn], for_date: date
) -> tuple[list[Alert], list[Alert]]:
    """Persist alerts with de-duplication. Returns (new_alerts, existing_alerts)."""
    new, existing = [], []
    seen: set[tuple[str, str, str, str]] = set()
    for a in alerts:
        key = (a.module, a.alert_type, a.entity_type, a.entity_id)
        if key in seen:
            continue
        seen.add(key)
        found = find_existing(session, a, for_date)
        if found is not None:
            existing.append(found)
            continue
        row = Alert(
            module=a.module,
            alert_type=a.alert_type,
            severity=a.severity,
            entity_type=a.entity_type,
            entity_id=a.entity_id,
            client_id=a.client_id,
            title=a.title,
            facts=a.facts,
            created_for_date=for_date,
            status="open",
        )
        session.add(row)
        session.flush()
        audit.log(session, "alert_created", None, "alert", row.alert_id,
                  after={"module": a.module, "type": a.alert_type, "entity": a.entity_id,
                         "severity": a.severity})
        new.append(row)
    return new, existing


def set_status(session: Session, alert: Alert, status: str, user: DemoUser | None = None) -> None:
    if status not in ALERT_STATUSES:
        raise ValueError(f"invalid alert status {status}")
    before = alert.status
    alert.status = status
    if status == "resolved":
        alert.resolved_at = now_ist()
    session.flush()
    audit.log(session, "alert_status_changed", user, "alert", alert.alert_id,
              before={"status": before}, after={"status": status})


def open_alerts(session: Session, module: str | None = None, up_to: date | None = None) -> list[Alert]:
    q = select(Alert).where(Alert.status == "open")
    if module:
        q = q.where(Alert.module == module)
    if up_to:
        q = q.where(Alert.created_for_date <= up_to)
    return list(session.execute(q.order_by(Alert.alert_id)).scalars())
