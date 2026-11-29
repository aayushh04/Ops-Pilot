from datetime import date, datetime
from decimal import Decimal as D

from opspilot.core.formatting import IST
from opspilot.core.rules import ipo, mf_sip
from opspilot.core.rules.mf_sip import Debit


def debits(*statuses):
    return [Debit(date(2026, m + 1, 5), s) for m, s in enumerate(statuses)]


def test_consecutive_failures():
    assert mf_sip.consecutive_failures(debits("success", "failed", "failed")) == 2
    assert mf_sip.consecutive_failures(debits("failed", "success")) == 0
    assert mf_sip.consecutive_failures([]) == 0


def test_bounce_classification():
    a1 = mf_sip.assess_bounce(debits("success", "failed"), is_first_debit=False)
    assert (a1.alert_type, a1.severity, a1.remaining_before_cancel) == ("sip_bounce_warning", "warning", 2)
    a2 = mf_sip.assess_bounce(debits("success", "failed", "failed"), is_first_debit=False)
    assert (a2.alert_type, a2.severity, a2.remaining_before_cancel) == ("sip_bounce_high", "high", 1)
    a3 = mf_sip.assess_bounce(debits("failed", "failed", "failed"), is_first_debit=False)
    assert a3.alert_type == "sip_cancelled"
    a4 = mf_sip.assess_bounce(debits("failed"), is_first_debit=True)
    assert a4.alert_type == "sip_first_debit_failed" and a4.severity == "high"
    assert mf_sip.assess_bounce(debits("failed", "success"), is_first_debit=False) is None


def test_next_due_and_ending_soon():
    assert mf_sip.next_due_date(date(2026, 12, 5), 5) == date(2027, 1, 5)
    assert mf_sip.ending_soon(date(2026, 12, 30), date(2026, 12, 7))
    assert not mf_sip.ending_soon(date(2027, 1, 7), date(2026, 12, 7))
    assert not mf_sip.ending_soon(date(2026, 12, 7), date(2026, 12, 7))


def test_elss_unlock_per_instalment():
    assert mf_sip.elss_unlock_date(date(2023, 12, 10)) == date(2026, 12, 10)
    assert mf_sip.elss_unlock_date(date(2024, 1, 10)) == date(2027, 1, 10)


def test_ter_cost():
    assert mf_sip.yearly_ter_cost(D("100000"), D("1.80")) == D("1800.00")


def test_ipo_timeline():
    tl = ipo.timeline(date(2026, 12, 7))  # Aarav Packaging, closes Monday
    assert (tl.allotment, tl.unblock, tl.listing) == (date(2026, 12, 8), date(2026, 12, 9),
                                                      date(2026, 12, 10))
    tl2 = ipo.timeline(date(2026, 12, 23))  # skips the 25 Dec holiday and the weekend
    assert tl2.allotment == date(2026, 12, 24) and tl2.unblock == date(2026, 12, 28)


def test_countdown():
    cut = datetime(2026, 12, 7, 17, 0, tzinfo=IST)
    assert ipo.minutes_to_cutoff(datetime(2026, 12, 7, 8, 0, tzinfo=IST), cut) == 540
    assert ipo.minutes_to_cutoff(datetime(2026, 12, 7, 17, 30, tzinfo=IST), cut) < 0


def test_unblock_overdue():
    due = date(2026, 12, 9)
    assert not ipo.unblock_overdue("not_allotted", True, date(2026, 12, 9), due, date(2026, 12, 10))
    assert ipo.unblock_overdue("not_allotted", True, date(2026, 12, 14), due, date(2026, 12, 10))
    assert ipo.unblock_overdue("not_allotted", True, None, due, date(2026, 12, 10))
    assert not ipo.unblock_overdue("not_allotted", True, None, due, date(2026, 12, 9))
    assert not ipo.unblock_overdue("allotted", True, None, due, date(2026, 12, 10))
    assert not ipo.unblock_overdue("rejected", False, None, due, date(2026, 12, 10))  # never blocked


def test_listing_gain():
    gain, pct = ipo.listing_gain(D("242"), D("268.50"), 61)
    assert gain == D("1616.50") and pct == D("10.95")
    loss, lpct = ipo.listing_gain(D("100"), D("90"), 150)
    assert loss == D("-1500.00") and lpct == D("-10.00")
