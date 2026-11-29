"""M4 IPO, NCD & Bonds Desk: daily checks, outcome tracking, brief lines and page data."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from opspilot.core import alerts, asof, clock, outcomes
from opspilot.core.ai.templates import _time12
from opspilot.core.config import rule
from opspilot.core.models import Alert, Client, Ipo, IpoApplication, Outcome
from opspilot.core.rules import ipo as r
from opspilot.core.schemas import AlertIn
from opspilot.jobs.registry import ModuleJob, register

MODULE = "M4"
PAGE = "pages/13_IPO_Bonds_Desk.py"


def eval_time(session: Session, d: date) -> datetime:
    """The moment the job evaluates: date d at the simulated time of day (08:00 default)."""
    return clock.combine_ist(d, clock.get_sim_time(session))


@dataclass
class AppRow:
    app: IpoApplication
    ipo: Ipo
    client: Client


def load_apps(session: Session, ipo_ids: list[str] | None = None,
              rm_id: str | None = None) -> list[AppRow]:
    q = (select(IpoApplication, Ipo, Client).join(Ipo, Ipo.ipo_id == IpoApplication.ipo_id)
         .join(Client, Client.client_id == IpoApplication.client_id))
    if ipo_ids is not None:
        q = q.where(IpoApplication.ipo_id.in_(ipo_ids))
    if rm_id:
        q = q.where(Client.rm_id == rm_id)
    return [AppRow(a, i, c) for a, i, c in session.execute(q.order_by(IpoApplication.app_id))]


def ipos(session: Session) -> list[Ipo]:
    return list(session.execute(select(Ipo).order_by(Ipo.open_date)).scalars())


def chase_list(session: Session, now: datetime, rm_id: str | None = None) -> list[AppRow]:
    """Closing-day applications whose UPI mandate is still pending right now."""
    closing = [i.ipo_id for i in ipos(session) if i.close_date == now.date()]
    return [x for x in load_apps(session, closing, rm_id)
            if asof.mandate_status(x.app, x.ipo, now) == "pending"]


def _base_facts(x: AppRow) -> dict:
    return {"client_name": x.client.name, "client_id": x.client.client_id,
            "app_id": x.app.app_id, "company": x.ipo.company, "lots": x.app.lots,
            "amount": x.app.amount_blocked}


def check(session: Session, today: date) -> list[AlertIn]:
    now = eval_time(session, today)
    cutoff = rule("ipo.upi_mandate_cutoff_time")
    out: list[AlertIn] = []
    for x in chase_list(session, now):
        out.append(AlertIn(
            module=MODULE, alert_type="ipo_upi_pending", severity="critical",
            entity_type="ipo_application", entity_id=x.app.app_id, client_id=x.client.client_id,
            once=True, title=f"{x.ipo.company} closes today: UPI mandate pending · {x.client.name}",
            facts=_base_facts(x) | {"close_date": x.ipo.close_date, "cutoff_time": cutoff},
        ))

    window = int(rule("ipo.result_message_window_days"))
    for ipo in ipos(session):
        tl = r.timeline(ipo.close_date)
        if ipo.allotment_date <= today <= ipo.allotment_date + timedelta(days=window):
            for x in load_apps(session, [ipo.ipo_id]):
                f = _base_facts(x)
                status = x.app.application_status
                if status == "allotted":
                    price = Decimal(ipo.final_issue_price)
                    out.append(AlertIn(
                        module=MODULE, alert_type="ipo_allotted", severity="info",
                        entity_type="ipo_application", entity_id=x.app.app_id,
                        client_id=x.client.client_id, once=True,
                        title=f"{ipo.company}: allotted {x.app.allotted_shares} shares · {x.client.name}",
                        facts=f | {"allotted_shares": x.app.allotted_shares, "issue_price": price,
                                   "amount_debited": price * x.app.allotted_shares,
                                   "credit_date": tl.unblock, "listing_date": tl.listing}))
                elif status == "not_allotted":
                    out.append(AlertIn(
                        module=MODULE, alert_type="ipo_not_allotted", severity="info",
                        entity_type="ipo_application", entity_id=x.app.app_id,
                        client_id=x.client.client_id, once=True,
                        title=f"{ipo.company}: not allotted · {x.client.name}",
                        facts=f | {"unblock_by": tl.unblock}))
                elif status == "rejected":
                    out.append(AlertIn(
                        module=MODULE, alert_type="ipo_rejected", severity="warning",
                        entity_type="ipo_application", entity_id=x.app.app_id,
                        client_id=x.client.client_id, once=True,
                        title=f"{ipo.company}: rejected ({r.REJECTION_LABEL.get(x.app.rejection_reason, '')})"
                              f" · {x.client.name}",
                        facts=f | {"reason": x.app.rejection_reason, "cutoff_time": cutoff,
                                   "close_date": ipo.close_date}))
        if tl.unblock < today <= tl.unblock + timedelta(days=10):
            for x in load_apps(session, [ipo.ipo_id]):
                if r.unblock_overdue(x.app.application_status, x.app.upi_mandate_status == "accepted",
                                     x.app.unblocked_at, tl.unblock, today):
                    out.append(AlertIn(
                        module=MODULE, alert_type="ipo_unblock_pending", severity="high",
                        entity_type="ipo_application", entity_id=x.app.app_id,
                        client_id=x.client.client_id, once=True,
                        title=f"{ipo.company}: blocked money not released after T+2 · {x.client.name}",
                        facts=_base_facts(x) | {"unblock_by": tl.unblock}))
    return out


def track_outcomes(session: Session, today: date) -> int:
    """UPI chase: completed if the mandate was approved before the cut-off, else missed."""
    now = eval_time(session, today)
    rows = session.execute(
        select(Alert).outerjoin(Outcome, Outcome.alert_id == Alert.alert_id)
        .where(Alert.module == MODULE, Alert.alert_type == "ipo_upi_pending",
               Outcome.outcome_id.is_(None))
    ).scalars().all()
    n = 0
    for a in rows:
        app = session.execute(select(IpoApplication).where(
            IpoApplication.app_id == a.entity_id)).scalar_one()
        ipo = session.execute(select(Ipo).where(Ipo.ipo_id == app.ipo_id)).scalar_one()
        cut = asof.upi_cutoff(ipo)
        if now <= cut:
            continue
        accepted = asof.mandate_status(app, ipo, cut) == "accepted"
        outcomes.record_outcome(session, a, "ipo_completed" if accepted else "ipo_missed", today,
                                Decimal(app.amount_blocked))
        n += 1
    for a in session.execute(select(Alert).where(
            Alert.module == MODULE, Alert.alert_type == "ipo_unblock_pending",
            Alert.status.in_(("open", "actioned")))).scalars():
        app = session.execute(select(IpoApplication).where(
            IpoApplication.app_id == a.entity_id)).scalar_one()
        if app.unblocked_at is not None and app.unblocked_at <= today:
            alerts.set_status(session, a, "resolved")
    return n


def brief(session: Session, today: date) -> list[dict]:
    now = eval_time(session, today)
    lines = []
    for ipo in ipos(session):
        tl = r.timeline(ipo.close_date)
        if ipo.close_date == today:
            pending = len([x for x in load_apps(session, [ipo.ipo_id])
                           if asof.mandate_status(x.app, ipo, now) == "pending"])
            lines.append({"text": f"{ipo.company} closes TODAY · {pending} applications awaiting "
                                  f"UPI approval (cut-off {_time12(rule('ipo.upi_mandate_cutoff_time'))})",
                          "page": PAGE, "count": pending, "severity": "critical"})
        elif ipo.open_date <= today < ipo.close_date:
            lines.append({"text": f"{ipo.company} is open · closes {ipo.close_date:%d %b}",
                          "page": PAGE, "count": 0})
        if ipo.allotment_date == today:
            lines.append({"text": f"{ipo.company}: allotment today", "page": PAGE, "count": 0})
        if ipo.listing_date == today:
            lines.append({"text": f"{ipo.company} lists today (issue price ₹{ipo.final_issue_price})",
                          "page": PAGE, "count": 0})
        if tl.unblock < today <= tl.unblock + timedelta(days=10):
            overdue = sum(1 for x in load_apps(session, [ipo.ipo_id]) if r.unblock_overdue(
                x.app.application_status, x.app.upi_mandate_status == "accepted",
                x.app.unblocked_at, tl.unblock, today))
            if overdue:
                lines.append({"text": f"{ipo.company}: {overdue} refunds not unblocked after T+2",
                              "page": PAGE, "count": overdue, "severity": "high"})
        if today < ipo.open_date <= today + timedelta(days=14):
            lines.append({"text": f"Upcoming: {ipo.company} opens {ipo.open_date:%d %b}",
                          "page": PAGE, "count": 0})
    return lines or [{"text": "No IPO activity today", "page": PAGE, "count": 0}]


# ---------------------------------------------------------------------------
# Page helpers
# ---------------------------------------------------------------------------

FUNNEL = ["submitted", "mandate accepted", "valid", "allotted", "not allotted", "rejected"]


def funnel(rows: list[AppRow], now: datetime) -> dict[str, int]:
    """Counts at each stage of the application journey, as of now."""
    c: Counter[str] = Counter()
    for x in rows:
        if asof.mandate_status(x.app, x.ipo, now) == "not_submitted":
            continue
        c["submitted"] += 1
        if asof.mandate_status(x.app, x.ipo, now) == "accepted":
            c["mandate accepted"] += 1
        st = asof.application_status(x.app, x.ipo, now)
        if st in ("valid", "allotted", "not_allotted"):
            c["valid"] += 1
        if st in ("allotted", "not_allotted", "rejected"):
            c[st.replace("_", " ")] += 1
    return {k: c.get(k, 0) for k in FUNNEL}


def rejection_breakdown(rows: list[AppRow], now: datetime) -> dict[str, int]:
    c: Counter[str] = Counter()
    for x in rows:
        if asof.application_status(x.app, x.ipo, now) == "rejected":
            reason = (x.app.rejection_reason if now.date() >= x.ipo.allotment_date
                      else "mandate_not_accepted")
            c[reason] += 1
    return dict(c)


register(ModuleJob(MODULE, check, brief))
outcomes.register_checker(MODULE, track_outcomes)
