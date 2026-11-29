from datetime import date

from sqlalchemy import func, select

from opspilot.core import clock
from opspilot.core.models import AuditLog, DailyBrief
from opspilot.jobs.run_daily import advance_one_day, run_for_date


def test_daily_job_is_idempotent(session):
    d = date(2026, 12, 7)
    p1 = run_for_date(session, d)
    p2 = run_for_date(session, d)
    assert p1["sections"] == p2["sections"]
    assert session.execute(select(func.count()).select_from(DailyBrief)).scalar_one() == 1


def test_advance_one_day(session):
    new = advance_one_day(session)
    assert new == date(2026, 12, 8)
    assert clock.get_today(session) == new
    assert session.get(DailyBrief, new) is not None
    actions = {a for (a,) in session.execute(select(AuditLog.action))}
    assert {"sim_date_advanced", "daily_job_run"} <= actions
