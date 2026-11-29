"""Simulated clock.

The demo runs on a simulated "today" (default 2026-12-07) stored in app_settings, plus
a simulated time of day (default 08:00, when the brief is built). All queries filter
to data dated on or before simulated today, so moving the date forward reveals the
next day's events (e.g. a SIP debit that succeeds) exactly as they would happen live.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from opspilot.core.config import rule
from opspilot.core.formatting import IST
from opspilot.core.models import AppSetting

KEY_TODAY = "sim_today"
KEY_TIME = "sim_time"


def default_today() -> date:
    return date.fromisoformat(rule("app.default_sim_today"))


def default_time() -> time:
    return time.fromisoformat(rule("app.default_sim_time"))


def _get(session: Session, key: str) -> str | None:
    row = session.execute(select(AppSetting).where(AppSetting.key == key)).scalar_one_or_none()
    return row.value if row else None


def _set(session: Session, key: str, value: str) -> None:
    row = session.get(AppSetting, key)
    if row is None:
        session.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    session.flush()


def get_today(session: Session) -> date:
    val = _get(session, KEY_TODAY)
    return date.fromisoformat(val) if val else default_today()


def get_sim_time(session: Session) -> time:
    val = _get(session, KEY_TIME)
    return time.fromisoformat(val) if val else default_time()


def set_today(session: Session, d: date) -> None:
    _set(session, KEY_TODAY, d.isoformat())


def set_sim_time(session: Session, t: time) -> None:
    _set(session, KEY_TIME, t.strftime("%H:%M"))


def sim_now(session: Session) -> datetime:
    """Simulated 'now' in IST: simulated today at the simulated time of day."""
    return combine_ist(get_today(session), get_sim_time(session))


def combine_ist(d: date, t: time) -> datetime:
    return datetime.combine(d, t, tzinfo=IST)


def end_of_day(d: date) -> datetime:
    return datetime.combine(d, time(23, 59, 59), tzinfo=IST)


# ---------------------------------------------------------------------------
# Trading calendar helpers (weekends + the demo holiday list in rules.yaml)
# ---------------------------------------------------------------------------

def holidays() -> set[date]:
    return {date.fromisoformat(d) for d in rule("market.holidays", [])}


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in holidays()


def add_working_days(d: date, n: int) -> date:
    """T+n in exchange working days (used for IPO T+1/T+2/T+3 and payouts)."""
    step = 1 if n >= 0 else -1
    remaining = abs(n)
    cur = d
    while remaining:
        cur += timedelta(days=step)
        if is_trading_day(cur):
            remaining -= 1
    return cur


def trading_days(start: date, end: date) -> list[date]:
    out, cur = [], start
    while cur <= end:
        if is_trading_day(cur):
            out.append(cur)
        cur += timedelta(days=1)
    return out


def last_weekday_of_month(year: int, month: int, weekday: int) -> date:
    """e.g. weekday=1 (Tuesday) -> the last Tuesday of the month."""
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    d = nxt - timedelta(days=1)
    while d.weekday() != weekday:
        d -= timedelta(days=1)
    return d


def monthly_expiry(year: int, month: int) -> date:
    """F&O monthly expiry: last Tuesday; if that is a holiday, the previous trading day."""
    d = last_weekday_of_month(year, month, 1)
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d
