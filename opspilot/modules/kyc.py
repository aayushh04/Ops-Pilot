"""M1 Onboarding & KYC Checker: application checks, dormant accounts, closure blockers."""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from opspilot.core import audit, clock
from opspilot.core.client360 import ledger_balance
from opspilot.core.models import Client, ClosureRequest, FnoPosition, Holding, KycApplication, Trade
from opspilot.core.roles import DemoUser, can_approve
from opspilot.core.rules import kyc as r
from opspilot.core.schemas import AlertIn
from opspilot.jobs.registry import ModuleJob, register

MODULE = "M1"
PAGE = "pages/10_KYC_Onboarding.py"


def assess_applications(session: Session, today: date) -> list[tuple[KycApplication, list[r.Flag]]]:
    now = clock.combine_ist(today, clock.get_sim_time(session))
    pans = set(session.execute(select(Client.pan)).scalars())
    apps = session.execute(select(KycApplication).where(KycApplication.submitted_at <= now)
                           .order_by(KycApplication.submitted_at)).scalars().all()
    return [(a, r.check_application(a.pan, a.name_on_pan, a.name_on_bank, a.docs, a.segments_requested,
                                    pans)) for a in apps]


def dormant_candidates(session: Session, today: date) -> list[tuple[Client, date]]:
    last = dict(session.execute(select(Trade.client_id, func.max(Trade.trade_date))
                                .where(Trade.trade_date <= today).group_by(Trade.client_id)).all())
    out = []
    for c in session.execute(select(Client).where(Client.account_status == "active")).scalars():
        ref = last.get(c.client_id) or c.onboarding_date
        if r.is_dormant(ref, today):
            out.append((c, ref))
    return out


def closure_checks(session: Session, today: date) -> list[tuple[ClosureRequest, Client, list[str]]]:
    now = clock.combine_ist(today, clock.get_sim_time(session))
    out = []
    for cr, c in session.execute(select(ClosureRequest, Client).join(Client, Client.client_id == ClosureRequest.client_id)
                                 .where(ClosureRequest.requested_at <= now)).all():
        pos = session.execute(select(func.count()).select_from(FnoPosition).where(
            FnoPosition.client_id == c.client_id, FnoPosition.as_of_date == today)).scalar_one()
        hold = session.execute(select(func.count()).select_from(Holding).where(
            Holding.client_id == c.client_id)).scalar_one()
        out.append((cr, c, r.closure_blockers(pos, ledger_balance(session, c.client_id, today), hold)))
    return out


def check(session: Session, today: date) -> list[AlertIn]:
    out: list[AlertIn] = []
    for a, flags in assess_applications(session, today):
        if a.status != "submitted" or not flags:
            continue
        before = a.status
        a.status = "flagged"
        a.flags = [f.message for f in flags]
        audit.log(session, "kyc_flagged", None, "kyc_application", a.app_id,
                  before={"status": before}, after={"status": "flagged", "flags": a.flags})
        sev = "high" if any(f.code in ("duplicate_pan", "pan_format", "pan_not_individual") for f in flags) else "warning"
        out.append(AlertIn(module=MODULE, alert_type="kyc_flagged", severity=sev, entity_type="kyc_application",
                           entity_id=a.app_id, once=True,
                           title=f"KYC application {a.app_id} flagged ({len(flags)} issue(s)) · {a.applicant_name}",
                           facts={"applicant_name": a.applicant_name, "app_id": a.app_id,
                                  "issues": [f.client_text for f in flags if f.client_text],
                                  "codes": [f.code for f in flags]}))
    for c, last in dormant_candidates(session, today):
        before = {"account_status": c.account_status, "kyc_status": c.kyc_status}
        c.account_status, c.kyc_status = "dormant", "rekyc_due"
        audit.log(session, "client_marked_dormant", None, "client", c.client_id, before=before,
                  after={"account_status": "dormant", "kyc_status": "rekyc_due", "last_trade": last})
        out.append(AlertIn(module=MODULE, alert_type="client_dormant", severity="warning", entity_type="client",
                           entity_id=f"{c.client_id}:dormant", client_id=c.client_id, once=True,
                           title=f"No trade since {last:%d %b %Y}: marked dormant, re-KYC needed · {c.name}",
                           facts={"client_name": c.name, "client_id": c.client_id, "last_trade": last}))
    for cr, c, blockers in closure_checks(session, today):
        if cr.status != "open":
            continue
        cr.status = "blocked" if blockers else "ready"
        audit.log(session, "closure_checked", None, "closure_request", cr.request_id,
                  before={"status": "open"}, after={"status": cr.status, "blockers": blockers})
        if blockers:
            out.append(AlertIn(module=MODULE, alert_type="closure_blocked", severity="warning",
                               entity_type="closure_request", entity_id=cr.request_id, client_id=c.client_id,
                               once=True, title=f"Closure {cr.request_id} blocked ({len(blockers)}) · {c.name}",
                               facts={"client_name": c.name, "client_id": c.client_id,
                                      "request_id": cr.request_id, "blockers": blockers}))
    return out


def decide_application(session: Session, app: KycApplication, approve: bool, user: DemoUser) -> None:
    if not can_approve(user, MODULE):
        raise PermissionError(f"{user.role_label} cannot decide KYC applications")
    before = app.status
    app.status = "approved" if approve else "rejected"
    audit.log(session, "kyc_decided", user, "kyc_application", app.app_id,
              before={"status": before}, after={"status": app.status})


def brief(session: Session, today: date) -> list[dict]:
    apps = assess_applications(session, today)
    pending = [a for a, _ in apps if a.status in ("submitted", "flagged")]
    flagged = [a for a in pending if a.status == "flagged"]
    dormant = session.execute(select(func.count()).select_from(Client).where(
        Client.account_status == "dormant")).scalar_one()
    blocked = session.execute(select(func.count()).select_from(ClosureRequest).where(
        ClosureRequest.status == "blocked")).scalar_one()
    return [{"text": f"{len(pending)} KYC applications pending · {len(flagged)} flagged · {dormant} dormant "
                     f"accounts · {blocked} closure requests blocked", "page": PAGE, "count": len(flagged),
             "severity": "warning" if flagged else None}]


register(ModuleJob(MODULE, check, brief))
