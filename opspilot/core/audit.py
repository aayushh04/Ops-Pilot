"""Append-only audit log. Every state change in OpsPilot writes one row here."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from opspilot.core.formatting import now_ist
from opspilot.core.models import AppSetting, AuditLog
from opspilot.core.roles import SYSTEM_USER, DemoUser
from opspilot.core.schemas import jsonable


def _sim_date(session: Session) -> date | None:
    row = session.execute(
        select(AppSetting).where(AppSetting.key == "sim_today")
    ).scalar_one_or_none()
    return date.fromisoformat(row.value) if row else None


def log(
    session: Session,
    action: str,
    user: DemoUser | None = None,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> AuditLog:
    """Write one audit row. There is deliberately no update/delete function."""
    user = user or SYSTEM_USER
    row = AuditLog(
        ts=now_ist(),
        sim_date=_sim_date(session),
        user=user.name,
        role=user.role,
        action=action,
        entity_type=entity_type,
        entity_id=None if entity_id is None else str(entity_id),
        before=jsonable(before) if before is not None else None,
        after=jsonable(after) if after is not None else None,
    )
    session.add(row)
    session.flush()
    return row
