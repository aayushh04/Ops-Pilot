"""Daily job: run every module's checks for a date and build the Daily Ops Brief.

    python -m opspilot.jobs.run_daily --date 2026-12-07

Steps (idempotent for the same date):
  1. record outcomes for earlier alerts (did the SIP debit succeed? was the shortfall cleared?)
  2. run each registered module check for date D -> alerts (de-duplicated)
  3. create a draft for every new alert that has a template
  4. build the brief payload and save it to daily_briefs
Modules register themselves in opspilot/jobs/registry.py.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from opspilot.core import alerts, audit, clock, drafts, outcomes
from opspilot.core.ai import templates
from opspilot.core.db import session_scope
from opspilot.core.formatting import now_ist
from opspilot.core.models import Alert, DailyBrief, Draft
from opspilot.core.roles import MODULES, DemoUser
from opspilot.jobs import registry


def run_for_date(session: Session, d: date) -> dict[str, Any]:
    registry.load_modules()
    outcome_counts = {mod: fn(session, d) for mod, fn in outcomes.checkers().items()}

    new_total, drafted = 0, 0
    per_module: dict[str, dict[str, int]] = {}
    for mod in registry.modules():
        found = mod.check(session, d)
        new, existing = alerts.raise_alerts(session, found, d)
        for a in new:
            if templates.has_template(a.alert_type):
                drafts.create_draft(session, a)
                drafted += 1
        per_module[mod.code] = {"alerts": len(new) + len(existing), "new": len(new)}
        new_total += len(new)

    payload = build_brief_payload(session, d)
    payload["job"] = {"outcomes": outcome_counts, "new_alerts": new_total, "drafts": drafted,
                      "per_module": per_module}
    brief = session.get(DailyBrief, d)
    if brief is None:
        session.add(DailyBrief(brief_date=d, payload=payload, generated_at=now_ist()))
    else:
        brief.payload = payload
        brief.generated_at = now_ist()
    session.flush()
    audit.log(session, "daily_job_run", None, "daily_brief", d.isoformat(),
              after={"new_alerts": new_total, "drafts": drafted})
    return payload


def build_brief_payload(session: Session, d: date) -> dict[str, Any]:
    """Generic section per module: open alerts by severity. Modules add their own lines."""
    rows = session.execute(
        select(Alert.module, Alert.severity, func.count())
        .where(Alert.created_for_date == d).group_by(Alert.module, Alert.severity)
    ).all()
    sections: dict[str, Any] = {}
    for module, sev, n in rows:
        sec = sections.setdefault(module, {"title": MODULES.get(module, module), "by_severity": {},
                                           "lines": []})
        sec["by_severity"][sev] = n
    for mod in registry.modules():
        if mod.brief is not None:
            sec = sections.setdefault(mod.code, {"title": MODULES[mod.code], "by_severity": {},
                                                 "lines": []})
            sec["lines"] = mod.brief(session, d)
    pending = session.execute(
        select(func.count()).select_from(Draft).where(Draft.status == "draft")
    ).scalar_one()
    mtd = outcomes.month_to_date(session, d)
    return {"date": d.isoformat(), "sections": sections, "pending_drafts": pending,
            "kpis": {k: {"count": v["count"], "value": str(v["value"])} for k, v in mtd.items()}}


def advance_one_day(session: Session, user: DemoUser | None = None) -> date:
    """Move simulated today forward one calendar day and run the daily job for it."""
    before = clock.get_today(session)
    after = before + timedelta(days=1)
    clock.set_today(session, after)
    audit.log(session, "sim_date_advanced", user, "app_setting", "sim_today",
              before={"sim_today": before}, after={"sim_today": after})
    run_for_date(session, after)
    return after


def advance_to(session: Session, target: date, user: DemoUser | None = None,
               progress: Callable[[date], None] | None = None) -> date:
    """Advance one day at a time (running the job each day) until simulated today = target."""
    cur = clock.get_today(session)
    while cur < target:
        cur = advance_one_day(session, user)
        if progress:
            progress(cur)
    return cur


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Run OpsPilot's daily checks for one date")
    ap.add_argument("--date", type=date.fromisoformat, default=None,
                    help="defaults to the simulated today stored in the database")
    ap.add_argument("--set-today", action="store_true",
                    help="also set simulated today to --date")
    ap.add_argument("--advance", action="store_true",
                    help="move simulated today forward one day and run (used by the daily workflow)")
    a = ap.parse_args(argv)
    with session_scope() as s:
        if a.advance:
            d = advance_one_day(s)
            print(f"Advanced simulated today to {d} and ran the daily job")
            return
        d = a.date or clock.get_today(s)
        if a.set_today:
            clock.set_today(s, d)
        payload = run_for_date(s, d)
    job = payload["job"]
    print(f"Daily job for {d}: {job['new_alerts']} new alerts, {job['drafts']} drafts, "
          f"{payload['pending_drafts']} drafts awaiting approval")


if __name__ == "__main__":
    main()
