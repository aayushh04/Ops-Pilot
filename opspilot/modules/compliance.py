"""M9 Compliance Watch: extract new circulars with compliance_graph, human review, tasks."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from opspilot.core import audit
from opspilot.core.ai.graphs import compliance_graph as cg
from opspilot.core.models import Circular, Task
from opspilot.core.roles import MODULES, DemoUser, can_approve
from opspilot.core.schemas import AlertIn
from opspilot.jobs.registry import ModuleJob, register

MODULE = "M9"
PAGE = "pages/18_Compliance_Watch.py"


def extract_circular(session: Session, c: Circular) -> dict[str, Any]:
    state = cg.run(c.title, c.issuer, c.date, c.text, session)
    c.extraction = {"data": state["extraction"], "errors": state.get("errors", []),
                    "injection_flagged": state["injection_flagged"],
                    "injection_reasons": state["injection_reasons"],
                    "generator": state.get("generator", "template")}
    session.flush()
    audit.log(session, "circular_extracted", None, "circular", c.circular_id,
              after={"flagged": state["injection_flagged"], "errors": len(state.get("errors", []))})
    return c.extraction


def check(session: Session, today: date) -> list[AlertIn]:
    out = []
    for c in session.execute(select(Circular).where(Circular.date <= today, Circular.review_status == "new")
                             ).scalars():
        ex = c.extraction or extract_circular(session, c)
        data = ex["data"]
        flagged = ex["injection_flagged"]
        due = min((a["due_date"] for a in data.get("action_items", []) if a.get("due_date")), default=None)
        out.append(AlertIn(
            module=MODULE, alert_type="circular_review", severity="critical" if flagged else "warning",
            entity_type="circular", entity_id=c.circular_id, once=True,
            title=(f"SUSPICIOUS content in circular: {c.title}" if flagged
                   else f"New circular to review: {c.title}"),
            facts={"circular_id": c.circular_id, "issuer": c.issuer, "date": c.date,
                   "affected_modules": data.get("affected_modules", []), "first_due": due,
                   "injection_reasons": ex["injection_reasons"]}))
    return out


def approve_review(session: Session, c: Circular, edited: dict[str, Any], user: DemoUser) -> list[Task]:
    """Compliance officer approves the (edited) extraction -> tasks are created."""
    if not can_approve(user, MODULE):
        raise PermissionError(f"{user.role_label} cannot approve circular reviews")
    if c.review_status == "reviewed":
        raise ValueError("Circular already reviewed")
    data = cg.CircularExtraction.model_validate(edited)
    tasks = []
    module = data.affected_modules[0] if data.affected_modules else MODULE
    for a in data.action_items:
        t = Task(module=module, title=a.action[:240], owner_role=a.owner_role, due_date=a.due_date,
                 status="open", source=c.circular_id)
        session.add(t)
        tasks.append(t)
    before = dict(c.extraction or {})
    c.extraction = (c.extraction or {}) | {"data": data.model_dump(mode="json"), "reviewed_by": user.name}
    c.review_status = "reviewed"
    session.flush()
    audit.log(session, "circular_reviewed", user, "circular", c.circular_id,
              before={"data": before.get("data")},
              after={"data": c.extraction["data"], "tasks": [t.task_id for t in tasks]})
    return tasks


def brief(session: Session, today: date) -> list[dict]:
    new = session.execute(select(Circular).where(Circular.date <= today, Circular.review_status == "new")
                          ).scalars().all()
    lines = []
    if new:
        mods = sorted({m for c in new for m in ((c.extraction or {}).get("data") or {}).get("affected_modules", [])})
        flagged = sum(1 for c in new if (c.extraction or {}).get("injection_flagged"))
        dues = [date.fromisoformat(a["due_date"]) if isinstance(a["due_date"], str) else a["due_date"]
                for c in new for a in ((c.extraction or {}).get("data") or {}).get("action_items", [])
                if a.get("due_date")]
        due_txt = ""
        if dues:
            n = (min(dues) - today).days
            due_txt = (f" · first action due in {n} days" if n >= 0
                       else f" · an action is overdue by {-n} days")
        lines.append({"text": f"{len(new)} new circular{'s' if len(new) != 1 else ''} · affects "
                              f"{', '.join(MODULES[m] for m in mods) or 'no module'}{due_txt}"
                              + (f" · {flagged} flagged suspicious" if flagged else ""),
                      "page": PAGE, "count": len(new), "severity": "critical" if flagged else None})
    open_tasks = session.execute(select(func.count()).select_from(Task).where(Task.status == "open")).scalar_one()
    overdue = session.execute(select(func.count()).select_from(Task).where(
        Task.status == "open", Task.due_date < today)).scalar_one()
    lines.append({"text": f"{open_tasks} open compliance tasks · {overdue} overdue", "page": PAGE,
                  "count": open_tasks})
    return lines


register(ModuleJob(MODULE, check, brief))
