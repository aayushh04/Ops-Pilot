"""Golden demo test (spec §13): seed 42 -> run_daily 2026-12-07 -> every Section 8 fixture
produces its expected alert and draft -> advance to 2027-01-06 -> Rahul's SIP saved."""

from datetime import date
from decimal import Decimal as D

from sqlalchemy import func, select

from opspilot.core import clock
from opspilot.core.models import Alert, Circular, Draft, Outcome, Ticket
from opspilot.jobs.run_daily import run_for_date
from opspilot.modules import partners as m8

TODAY = date(2026, 12, 7)

# fixture -> (client_id or entity, alert_type, severity, phrases the draft must contain)
EXPECTED = [
    ("C00001", "sip_bounce_high", "high", ["₹5,000", "5 December", "second missed instalment"]),
    ("C00002", "ipo_upi_pending", "critical", ["Aarav Packaging Ltd", "5 pm"]),
    ("C00003", "margin_shortfall", "high", ["₹4,500", "₹1,85,000", "₹26.55"]),
    ("C00004", "tax_harvest_note", "info", ["₹85,000", "₹40,000", "₹1,10,000"]),
    ("C00005", "ticket_reply", None, ["₹25,000", "6 December"]),
    ("C00007", "client_dormant", "warning", ["7 October 2025", "re-KYC"]),
    ("C00008", "renewal_reminder", "warning", ["₹2,00,000", "10 December", "Vindhya Finance Ltd"]),
    ("C00009", "stock_future_expiry", "warning", ["ZENITHSTL 29DEC2026 FUT", "physically settled"]),
]


def test_golden_demo(session):
    run_for_date(session, TODAY)

    for cid, atype, sev, phrases in EXPECTED:
        a = session.execute(select(Alert).where(Alert.client_id == cid, Alert.alert_type == atype)).scalar_one()
        if sev:
            assert a.severity == sev, (cid, a.severity)
        d = session.execute(select(Draft).where(Draft.alert_id == a.alert_id)).scalar_one()
        assert d.grounding_passed, (cid, d.grounding_issues)
        for p in phrases:
            assert p in d.body, (cid, p, d.body)

    # Karan: flagged, escalated, never drafted as an action
    k = session.execute(select(Ticket).where(Ticket.client_id == "C00006")).scalar_one()
    assert k.injection_flag and k.status == "escalated"
    assert session.execute(select(func.count()).select_from(Draft).where(Draft.client_id == "C00006")).scalar_one() == 0

    # Rohit Kumar (KYC): name mismatch + missing income proof
    rohit = session.execute(select(Alert).where(Alert.entity_id == "KYC0001")).scalar_one()
    assert set(rohit.facts["codes"]) == {"name_mismatch", "fno_income_proof"}

    # Lucknow Wealth Point: 40 clients, Nov payout exact
    st = m8.stats(session, TODAY, "P001")[0]
    assert len(st.clients) == 40 and st.last_month_payout(TODAY).net == D("70560.00")

    # Fictional lot-size circular: extracted, affects RMS
    c = session.execute(select(Circular).where(Circular.circular_id == "CIR001")).scalar_one()
    assert c.extraction["data"]["affected_modules"] == ["M2"]

    # Every draft of the day is grounded; nothing has left the approval queue
    assert session.execute(select(func.count()).select_from(Draft).where(
        Draft.grounding_passed.is_(False))).scalar_one() == 0
    assert session.execute(select(func.count()).select_from(Draft).where(
        Draft.status != "draft")).scalar_one() == 0

    # Advance to 6 Jan 2027: Rahul's January debit succeeded -> SIP saved
    clock.set_today(session, date(2027, 1, 6))
    run_for_date(session, date(2027, 1, 6))
    rahul = session.execute(select(Alert).where(Alert.client_id == "C00001",
                                                Alert.alert_type == "sip_bounce_high")).scalar_one()
    assert session.execute(select(Outcome.outcome_type).where(
        Outcome.alert_id == rahul.alert_id)).scalar_one() == "sip_saved"
