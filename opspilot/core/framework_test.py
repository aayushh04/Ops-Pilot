"""Phase 0 framework test: create one alert -> draft for a fixture client.

Proves the full chain (alert -> draft -> grounding -> approval -> outbox -> audit) before
any business module exists. Used by the Rules & Settings page and by tests.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from opspilot.core import alerts, audit, clock, drafts
from opspilot.core.client360 import ledger_balance
from opspilot.core.models import Alert, Client, Draft
from opspilot.core.roles import DemoUser
from opspilot.core.schemas import AlertIn


def create_test_alert(session: Session, client_id: str = "C00001",
                      user: DemoUser | None = None) -> tuple[Alert, Draft]:
    today = clock.get_today(session)
    c = session.execute(select(Client).where(Client.client_id == client_id)).scalar_one()
    a = AlertIn(
        module="SYS", alert_type="framework_test", severity="info", entity_type="client",
        entity_id=client_id, client_id=client_id,
        title=f"Framework test message for {c.name}",
        facts={"client_name": c.name, "as_of": today,
               "ledger_balance": ledger_balance(session, client_id, today)},
    )
    new, existing = alerts.raise_alerts(session, [a], today)
    alert = (new or existing)[0]
    draft = drafts.create_draft(session, alert, use_llm=False)
    audit.log(session, "framework_test_created", user, "alert", alert.alert_id)
    return alert, draft
