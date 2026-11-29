"""M5 Research Distribution: reformat analyst notes, hard-check numbers, distribute (simulated)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from opspilot.core import audit, clock, provider_safe
from opspilot.core.models import Client, Distribution, ResearchNote
from opspilot.core.roles import DemoUser, can_approve
from opspilot.core.rules import research as r
from opspilot.jobs.registry import ModuleJob, register

MODULE = "M5"
PAGE = "pages/14_Research_Distribution.py"


def fields(n: ResearchNote) -> r.NoteFields:
    return r.NoteFields(n.title, n.rating, Decimal(n.target_price), Decimal(n.stop_loss),
                        n.analyst_name, n.analyst_reg_no)


def versions(session: Session, n: ResearchNote) -> dict[str, str]:
    """Template versions; in LLM mode a reworded version is used only if it passes the check."""
    base = r.build_versions(fields(n))
    out = {}
    for ch, text in base.items():
        alt = provider_safe.reword(session, f"research_{ch}", fields(n).facts(), text)
        out[ch] = alt if alt and not r.verify_version(alt, fields(n)) else text
    return out


def distribution_list(session: Session, n: ResearchNote) -> list[Client]:
    return [c for c in session.execute(select(Client).order_by(Client.client_id)).scalars()
            if r.eligible(c.research_opt_in, c.risk_profile, c.account_status, list(n.suitable_risk_profiles))]


def distribute(session: Session, n: ResearchNote, final_versions: dict[str, str], user: DemoUser) -> int:
    """Analyst approval -> simulated distribution. Blocked if any version fails the hard check."""
    if not can_approve(user, MODULE):
        raise PermissionError(f"{user.role_label} cannot distribute research")
    if n.status == "distributed":
        raise ValueError("Note already distributed")
    problems = {ch: r.verify_version(t, fields(n)) for ch, t in final_versions.items()}
    problems = {k: v for k, v in problems.items() if v}
    if problems:
        audit.log(session, "research_blocked", user, "research_note", n.note_id, after={"problems": problems})
        raise ValueError(f"Distribution blocked: {problems}")
    now = clock.sim_now(session)
    recipients = distribution_list(session, n)
    for c in recipients:
        session.add(Distribution(note_id=n.note_id, client_id=c.client_id, channel="whatsapp", sent_at=now))
    before = n.status
    n.status = "distributed"
    session.flush()
    audit.log(session, "research_distributed", user, "research_note", n.note_id,
              before={"status": before}, after={"status": "distributed", "recipients": len(recipients),
                                                "versions": final_versions})
    return len(recipients)


def create_note(session: Session, user: DemoUser, title: str, body: str, rating: str, target: Decimal,
                stop_loss: Decimal, profiles: list[str]) -> ResearchNote:
    if not can_approve(user, MODULE):
        raise PermissionError("Only the research analyst can create notes")
    if rating not in r.RATINGS:
        raise ValueError("invalid rating")
    n_count = session.execute(select(func.count()).select_from(ResearchNote)).scalar_one()
    n = ResearchNote(note_id=f"RN{n_count + 1:03d}", analyst_name="Analyst Rao",
                     analyst_reg_no="RA-DEMO-0001 (fictional placeholder)", title=title, body=body,
                     rating=rating, target_price=target, stop_loss=stop_loss, suitable_risk_profiles=profiles,
                     created_at=clock.sim_now(session), status="approved")
    session.add(n)
    session.flush()
    audit.log(session, "research_note_created", user, "research_note", n.note_id,
              after={"title": title, "rating": rating, "target": target, "stop_loss": stop_loss})
    return n


def brief(session: Session, today: date) -> list[dict]:
    end = clock.end_of_day(today)
    waiting = session.execute(select(func.count()).select_from(ResearchNote).where(
        ResearchNote.status.in_(("draft", "approved")), ResearchNote.created_at <= end)).scalar_one()
    return [{"text": f"{waiting} research notes awaiting distribution", "page": PAGE, "count": waiting}]


register(ModuleJob(MODULE, lambda s, d: [], brief))
