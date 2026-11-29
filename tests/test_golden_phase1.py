"""Golden demo test (Phase 1 parts): seed 42 -> run 7 Dec -> fixtures alert and draft
correctly -> advance -> Rahul's SIP saved, Priya's IPO missed."""

from datetime import date, time
from decimal import Decimal as D

from sqlalchemy import func, select

from opspilot.core import clock
from opspilot.core.models import Alert, Draft, Outcome
from opspilot.core.portfolio import build_portfolio
from opspilot.core.reports.portfolio_review import build_pdf
from opspilot.jobs.run_daily import run_for_date
from opspilot.modules import ipo as m4

TODAY = date(2026, 12, 7)


def alert_for(session, client_id, alert_type):
    return session.execute(select(Alert).where(Alert.client_id == client_id,
                                               Alert.alert_type == alert_type)).scalar_one()


def draft_for(session, alert):
    return session.execute(select(Draft).where(Draft.alert_id == alert.alert_id)).scalar_one()


def test_golden_phase1(session):
    payload = run_for_date(session, TODAY)

    # Rahul: 2 consecutive failures -> high priority, grounded template matching the spec
    a = alert_for(session, "C00001", "sip_bounce_high")
    assert a.severity == "high" and a.facts["consecutive_failures"] == 2
    d = draft_for(session, a)
    assert d.grounding_passed and d.generator == "template"
    assert d.body == (
        "Hi Rahul, your SIP of ₹5,000 in Saffron Flexi Cap Fund couldn't be debited on 5 December "
        "because of low balance. This is the second missed instalment in a row. If the January "
        "debit also fails, the SIP will be cancelled. Please keep ₹5,000 in your account before "
        "5 January. Reply here if you'd like to change the amount or date.")

    # Priya: closing-day UPI reminder, critical
    a = alert_for(session, "C00002", "ipo_upi_pending")
    assert a.severity == "critical" and a.facts["company"] == "Aarav Packaging Ltd"
    d = draft_for(session, a)
    assert d.grounding_passed and "5 pm" in d.body and "₹14,762" in d.body

    # Neha: internal tax-harvesting note with exact numbers
    a = alert_for(session, "C00004", "tax_harvest_note")
    assert D(a.facts["headroom"]) == D("85000") and D(a.facts["harvestable"]) == D("85000")
    d = draft_for(session, a)
    assert d.audience == "internal" and d.channel == "internal" and d.grounding_passed
    assert "₹85,000" in d.body and "not tax advice" in d.body

    # Every draft created today passed grounding
    assert session.execute(select(func.count()).select_from(Draft).where(
        Draft.grounding_passed.is_(False))).scalar_one() == 0

    # The brief mentions all three
    m3_text = " ".join(x["text"] for x in payload["sections"]["M3"]["lines"])
    m4_text = " ".join(x["text"] for x in payload["sections"]["M4"]["lines"])
    assert "SIP bounces" in m3_text and "tax-harvesting notes" in m3_text
    assert "Aarav Packaging Ltd closes TODAY" in m4_text

    # Advance: next day Priya's mandate has expired -> missed
    clock.set_today(session, date(2026, 12, 8))
    run_for_date(session, date(2026, 12, 8))
    priya = alert_for(session, "C00002", "ipo_upi_pending")
    assert session.execute(select(Outcome.outcome_type).where(
        Outcome.alert_id == priya.alert_id)).scalar_one() == "ipo_missed"
    # ...and allotment-day messages exist for Aarav
    assert session.execute(select(func.count()).select_from(Alert).where(
        Alert.alert_type.in_(("ipo_allotted", "ipo_not_allotted")))).scalar_one() > 0

    # 6 Jan 2027: Rahul's Jan debit succeeded -> SIP saved
    clock.set_today(session, date(2027, 1, 6))
    run_for_date(session, date(2027, 1, 6))
    rahul = alert_for(session, "C00001", "sip_bounce_high")
    out = session.execute(select(Outcome).where(Outcome.alert_id == rahul.alert_id)).scalar_one()
    assert out.outcome_type == "sip_saved" and out.value == D("5000")
    assert session.get(Alert, rahul.alert_id).status == "resolved"


def test_priya_flagged_before_cutoff_missed_after(session):
    clock.set_sim_time(session, time(16, 59))
    now = m4.eval_time(session, TODAY)
    assert any(x.client.client_id == "C00002" for x in m4.chase_list(session, now))
    run_for_date(session, TODAY)
    priya = alert_for(session, "C00002", "ipo_upi_pending")
    assert session.execute(select(Outcome).where(Outcome.alert_id == priya.alert_id)
                           ).scalar_one_or_none() is None
    clock.set_sim_time(session, time(17, 1))
    assert not any(x.client.client_id == "C00002"
                   for x in m4.chase_list(session, m4.eval_time(session, TODAY)))
    run_for_date(session, TODAY)
    assert session.execute(select(Outcome.outcome_type).where(
        Outcome.alert_id == priya.alert_id)).scalar_one() == "ipo_missed"


def test_alerts_raised_once_per_bounce(session):
    run_for_date(session, TODAY)
    clock.set_today(session, date(2026, 12, 8))
    run_for_date(session, date(2026, 12, 8))
    n = session.execute(select(func.count()).select_from(Alert).where(
        Alert.client_id == "C00001", Alert.alert_type == "sip_bounce_high")).scalar_one()
    assert n == 1


def test_portfolio_review_pdf(session):
    p = build_portfolio(session, "C00004", TODAY)
    assert p.positions and p.value > 0 and p.xirr_pct is not None
    flexi = next(x for x in p.positions if x.category == "flexi_cap")
    assert flexi.units == D("2000.000") and flexi.cost == D("212000.00")  # lot 2 @ 106
    assert flexi.value == D("322000.00")  # 2,000 x 161
    assert p.extra_cost_regular_yearly > 0
    pdf = build_pdf(p)
    assert pdf[:4] == b"%PDF" and len(pdf) > 2000
