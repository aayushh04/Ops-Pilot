"""M10 Renewals & Maturities: FD/NCD maturities, insurance renewals, NPS minimum contribution."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from opspilot.core import outcomes
from opspilot.core.models import Alert, Client, Outcome, ProductHolding
from opspilot.core.rules import renewals as r
from opspilot.core.schemas import AlertIn
from opspilot.jobs.registry import ModuleJob, register

MODULE = "M10"
PAGE = "pages/19_Renewals.py"


def due_items(session: Session, today: date, rm_id: str | None = None):  # noqa: ANN201
    q = (select(ProductHolding, Client).join(Client, Client.client_id == ProductHolding.client_id)
         .where(ProductHolding.start_date <= today, ProductHolding.maturity_or_renewal_date >= today))
    if rm_id:
        q = q.where(Client.rm_id == rm_id)
    out = []
    for p, c in session.execute(q.order_by(ProductHolding.maturity_or_renewal_date)).all():
        stage = r.reminder_stage(today, p.maturity_or_renewal_date)
        if stage is not None:
            out.append((p, c, stage))
    return out


def check(session: Session, today: date) -> list[AlertIn]:
    out = []
    for p, c, stage in due_items(session, today):
        facts = {"client_name": c.name, "client_id": c.client_id, "product_type": p.product_type,
                 "provider": p.provider, "amount": p.amount, "due_date": p.maturity_or_renewal_date,
                 "days_left": (p.maturity_or_renewal_date - today).days, "stage": stage}
        if p.product_type == "nps":
            facts |= {"nps_minimum": r.nps_shortfall(Decimal(0)), "nps_shortfall": r.nps_shortfall(p.amount)}
        label = {"fd": "FD matures", "ncd": "NCD matures", "insurance": "Insurance renewal due",
                 "nps": "NPS contribution year ends"}[p.product_type]
        out.append(AlertIn(module=MODULE, alert_type="renewal_reminder", severity=r.stage_severity(stage),
                           entity_type="product", entity_id=f"{p.holding_id}:{stage}", client_id=c.client_id,
                           once=True, title=f"{label} {p.maturity_or_renewal_date:%d %b} ({stage}-day reminder) · {c.name}",
                           facts=facts))
    return out


def track_outcomes(session: Session, today: date) -> int:
    n = 0
    for a in session.execute(select(Alert).outerjoin(Outcome, Outcome.alert_id == Alert.alert_id)
                             .where(Alert.module == MODULE, Outcome.outcome_id.is_(None))).scalars():
        hid = a.entity_id.split(":")[0]
        p = session.execute(select(ProductHolding).where(ProductHolding.holding_id == hid)).scalar_one()
        if p.renewed_on is not None and p.renewed_on <= today:
            outcomes.record_outcome(session, a, "renewal_done", today, Decimal(p.amount))
            n += 1
    return n


def brief(session: Session, today: date) -> list[dict]:
    items = due_items(session, today)
    week = [x for x in items if x[2] <= 7]
    fds = sum(1 for p, _, _ in week if p.product_type in ("fd", "ncd"))
    ins = sum(1 for p, _, _ in week if p.product_type == "insurance")
    return [{"text": f"{fds} FDs/NCDs maturing and {ins} insurance renewals in the next 7 days · "
                     f"{len(items)} items in the 30-day window", "page": PAGE, "count": len(week)}]


register(ModuleJob(MODULE, check, brief))
outcomes.register_checker(MODULE, track_outcomes)
