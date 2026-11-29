"""Back-office rules (pure functions).

- Contract notes: the legal confirmation of each trade must reach the client within the
  configured hours (24) after the trading day ends (taken as market close, 15:30).
- Payouts: a withdrawal request should be processed within one working day.
- Running account settlement: brokers must periodically return unused client money, on the
  first Friday of the month (monthly clients) or of the quarter (Jan/Apr/Jul/Oct).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from opspilot.core.clock import add_working_days, combine_ist
from opspilot.core.config import rule

MARKET_CLOSE = time(15, 30)
QUARTER_MONTHS = (1, 4, 7, 10)


def contract_note_deadline(trade_date: date) -> datetime:
    return combine_ist(trade_date, MARKET_CLOSE) + timedelta(
        hours=int(rule("back_office.contract_note_max_hours")))


def contract_note_late(trade_date: date, sent_at: datetime | None, now: datetime) -> bool:
    """Late if the deadline has passed and the note was not sent by then."""
    deadline = contract_note_deadline(trade_date)
    if now < deadline:
        return False
    return sent_at is None or sent_at > deadline or sent_at > now


def payout_deadline(requested_at: datetime) -> datetime:
    """End of the next working day after the request."""
    d = add_working_days(requested_at.date(), int(rule("back_office.payout_delay_working_days")))
    return combine_ist(d, time(23, 59, 59))


def payout_delayed(requested_at: datetime, processed_at: datetime | None, now: datetime) -> bool:
    if now <= payout_deadline(requested_at):
        return False
    return processed_at is None or processed_at > now


def first_friday(year: int, month: int) -> date:
    d = date(year, month, 1)
    while d.weekday() != 4:
        d += timedelta(days=1)
    return d


def next_settlement_date(today: date, frequency: str) -> date:
    """Next running-account settlement date on or after today."""
    y, m = today.year, today.month
    for _ in range(15):
        if frequency == "monthly" or m in QUARTER_MONTHS:
            d = first_friday(y, m)
            if d >= today:
                return d
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    raise ValueError("no settlement date found")
