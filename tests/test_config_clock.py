from datetime import date

from opspilot.core import clock
from opspilot.core.config import META_KEYS, load_rules, rule


def test_every_block_has_metadata():
    for name, body in load_rules().items():
        for k in META_KEYS:
            assert k in body, f"{name} missing {k}"


def test_spec_values():
    assert rule("sip.consecutive_failures_to_cancel") == 3
    assert rule("margin.penalty.small_rate_pct") == 0.5
    assert rule("margin.penalty.gst_pct") == 18
    assert rule("tax.equity_ltcg_exemption") == 125000
    assert rule("ipo.upi_mandate_cutoff_time") == "17:00"
    assert rule("kyc.name_match_threshold") == 85
    assert rule("partners.tds_on_commission_pct") == 2
    assert rule("app.default_sim_today") == "2026-12-07"


def test_unknown_rule_default():
    assert rule("nope.missing", None) is None


def test_monthly_expiry_last_tuesday():
    assert clock.monthly_expiry(2026, 12) == date(2026, 12, 29)
    assert clock.monthly_expiry(2026, 11) == date(2026, 11, 24)
    # 26 Jan 2027 is a holiday in the demo calendar -> previous trading day
    assert clock.monthly_expiry(2027, 1) == date(2027, 1, 25)


def test_working_days_skip_weekends():
    # Aarav Packaging closes Monday 7 Dec: T+1 = 8 Dec, T+3 = 10 Dec
    assert clock.add_working_days(date(2026, 12, 7), 1) == date(2026, 12, 8)
    assert clock.add_working_days(date(2026, 12, 7), 3) == date(2026, 12, 10)
    # Friday + 1 -> Monday
    assert clock.add_working_days(date(2026, 12, 4), 1) == date(2026, 12, 7)
    # 25 Dec is a demo holiday
    assert clock.add_working_days(date(2026, 12, 24), 1) == date(2026, 12, 28)


def test_sim_clock_roundtrip(session):
    assert clock.get_today(session) == date(2026, 12, 7)
    clock.set_today(session, date(2026, 12, 8))
    assert clock.get_today(session) == date(2026, 12, 8)
    assert clock.sim_now(session).hour == 8
