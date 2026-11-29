"""'As of' helpers: derive the status of generated entities on the simulated date.

The synthetic data contains the whole timeline (through Jan 2027). These helpers
answer "what did this look like on simulated today?" from timestamps, so the demo
behaves correctly for any simulated date.
"""

from __future__ import annotations

from datetime import date, datetime, time

from opspilot.core.clock import combine_ist
from opspilot.core.config import rule
from opspilot.core.models import Ipo, IpoApplication, Payout, SipMandate


def ipo_status(ipo: Ipo, today: date) -> str:
    if today < ipo.open_date:
        return "upcoming"
    if today <= ipo.close_date:
        return "open"
    if today < ipo.allotment_date:
        return "closed"
    if today < ipo.listing_date:
        return "allotted"
    return "listed"


def upi_cutoff(ipo: Ipo) -> datetime:
    """UPI mandates must be accepted by the cut-off time on the closing day."""
    return combine_ist(ipo.close_date, time.fromisoformat(rule("ipo.upi_mandate_cutoff_time")))


def mandate_status(app: IpoApplication, ipo: Ipo, now: datetime) -> str:
    if now < app.submitted_at:
        return "not_submitted"
    if app.mandate_responded_at is not None and app.mandate_responded_at <= now:
        if app.mandate_responded_at <= upi_cutoff(ipo):
            return app.upi_mandate_status
        return "expired"
    if now > upi_cutoff(ipo):
        return "expired"
    return "pending"


def application_status(app: IpoApplication, ipo: Ipo, now: datetime) -> str:
    m = mandate_status(app, ipo, now)
    if m == "not_submitted":
        return "not_submitted"
    if now.date() >= ipo.allotment_date:
        return app.application_status
    if m in ("rejected", "expired"):
        return "rejected"
    if m == "accepted":
        return "valid"  # bid-level rejections are only known at allotment (T+1)
    return "submitted"


def payout_status(p: Payout, now: datetime) -> str:
    if now < p.requested_at:
        return "not_requested"
    if p.processed_at is not None and p.processed_at <= now:
        return p.status
    return "requested"


def sip_status(sip: SipMandate, today: date) -> str:
    if today < sip.start_date:
        return "registered"
    if sip.cancelled_on is not None and sip.cancelled_on <= today:
        return "cancelled"
    if sip.end_date < today:
        return "completed"
    return "paused" if sip.status == "paused" else "active"
