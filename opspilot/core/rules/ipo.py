"""IPO desk rules (pure functions).

How an IPO application via UPI works
- The client bids during the issue period. Their bank's UPI app then shows a *mandate*
  request; the client must approve it before the cut-off (5 pm, rules.yaml) on the closing
  day T. Approval *blocks* the money (it stays in their account but cannot be spent).
- If the mandate is not approved in time, the application is simply rejected. That is the
  single biggest avoidable reason clients miss an IPO, hence the closing-day chase list.
- T+1 (working day): allotment. T+2: blocked money released for unsuccessful bids and shares
  credited to demat. T+3: listing.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from opspilot.core.clock import add_working_days
from opspilot.core.config import rule

REJECTION_TEXT = {
    "mandate_not_accepted": "the UPI mandate was not approved before the cut-off time on the "
                            "closing day",
    "pan_mismatch": "the PAN on the application did not match the PAN linked to your demat "
                    "account",
    "multiple_applications": "more than one application was made with the same PAN, and only "
                             "one is allowed per PAN",
    "bid_below_final_price": "the bid price was below the final issue price",
    "insufficient_funds": "the bank account did not have enough balance to block the "
                          "application amount",
}
REJECTION_LABEL = {
    "mandate_not_accepted": "Mandate not accepted", "pan_mismatch": "PAN mismatch",
    "multiple_applications": "Multiple applications on one PAN",
    "bid_below_final_price": "Bid below final price", "insufficient_funds": "Insufficient funds",
}


@dataclass(frozen=True)
class Timeline:
    close: date
    allotment: date  # T+1
    unblock: date  # T+2 (refund/unblock and demat credit)
    listing: date  # T+3


def timeline(close_date: date) -> Timeline:
    return Timeline(
        close_date,
        add_working_days(close_date, int(rule("ipo.allotment_offset_days"))),
        add_working_days(close_date, int(rule("ipo.unblock_offset_days"))),
        add_working_days(close_date, int(rule("ipo.listing_offset_days"))),
    )


def minutes_to_cutoff(now: datetime, cutoff: datetime) -> int:
    """Countdown for the chase list (negative once the cut-off has passed)."""
    return int((cutoff - now).total_seconds() // 60)


def unblock_overdue(app_status: str, mandate_accepted: bool, unblocked_on: date | None,
                    unblock_due: date, today: date) -> bool:
    """Money should be released by T+2 for bids that got nothing. Overdue after that."""
    if app_status not in ("not_allotted", "rejected") or not mandate_accepted:
        return False
    if today <= unblock_due:
        return False
    return unblocked_on is None or unblocked_on > today


def listing_gain(issue_price: Decimal, listing_price: Decimal, shares: int) -> tuple[Decimal, Decimal]:
    """(gain in ₹ on allotted shares at the listing price, gain %)."""
    gain = ((listing_price - issue_price) * shares).quantize(Decimal("0.01"))
    pct = ((listing_price / issue_price - 1) * 100).quantize(Decimal("0.01"))
    return gain, pct
