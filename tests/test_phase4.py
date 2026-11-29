"""Phase 4: KYC, partners, research distribution, renewals."""

from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy import func, select

from opspilot.core import clock
from opspilot.core.models import (
    Alert,
    Client,
    Distribution,
    Draft,
    KycApplication,
    Outcome,
    ResearchNote,
)
from opspilot.core.roles import get_user
from opspilot.core.rules import kyc, partners, renewals, research
from opspilot.jobs.run_daily import run_for_date
from opspilot.modules import partners as m8
from opspilot.modules import research as m5

TODAY = date(2026, 12, 7)


# --- KYC ----------------------------------------------------------------------------------

@pytest.mark.parametrize("pan,ok,individual", [
    ("ABCPK1234F", True, True), ("ABCCK1234F", True, False), ("ABCPK12A4F", False, False),
    ("abcpk1234f", False, False), ("ABCPK1234", False, False),
])
def test_pan(pan, ok, individual):
    assert kyc.pan_format_ok(pan) == ok
    assert kyc.is_individual_pan(pan) == individual


def test_rohit_flags():
    docs = dict(pan=True, address_proof=True, bank_proof=True, photo=True, signature=True, income_proof=False)
    flags = kyc.check_application("BKRPK4821M", "Rohit Kumar", "Rohit K Sharma", docs, ["equity", "fno"], set())
    codes = {f.code for f in flags}
    assert codes == {"name_mismatch", "fno_income_proof"}
    assert kyc.name_match_score("Rohit Kumar", "Kumar Rohit") == 100  # word order does not matter


def test_dormant_rule():
    assert kyc.is_dormant(date(2025, 10, 7), TODAY)       # Sunita: 14 months
    assert not kyc.is_dormant(date(2026, 1, 7), TODAY)


def test_closure_blockers():
    b = kyc.closure_blockers(1, D("-2500"), 3)
    assert len(b) == 3 and "₹2,500" in b[1]
    assert kyc.closure_blockers(0, D("100"), 0) == []


def test_golden_kyc_and_dormant(session):
    run_for_date(session, TODAY)
    a = session.execute(select(KycApplication).where(KycApplication.app_id == "KYC0001")).scalar_one()
    assert a.status == "flagged" and len(a.flags) == 2
    al = session.execute(select(Alert).where(Alert.entity_id == "KYC0001")).scalar_one()
    d = session.execute(select(Draft).where(Draft.alert_id == al.alert_id)).scalar_one()
    assert d.grounding_passed and "income proof" in d.body and "match score" not in d.body
    sunita = session.execute(select(Client).where(Client.client_id == "C00007")).scalar_one()
    assert sunita.account_status == "dormant" and sunita.kyc_status == "rekyc_due"
    assert session.execute(select(func.count()).select_from(Alert).where(
        Alert.client_id == "C00007", Alert.alert_type == "client_dormant")).scalar_one() == 1


# --- partners -----------------------------------------------------------------------------

def test_lucknow_payout_exact():
    p = partners.payout(D("120000"), D("60"))
    assert (p.share_amount, p.tds, p.net) == (D("72000.00"), D("1440.00"), D("70560.00"))


def test_falling_activity_rule():
    assert partners.falling_activity(D("2000"), [D("10000"), D("9000"), D("8000")])
    assert not partners.falling_activity(D("8000"), [D("10000"), D("9000"), D("8000")])
    assert not partners.falling_activity(D("100"), [D("1000"), D("900"), D("800")])  # too small


def test_lucknow_from_data(session):
    st = m8.stats(session, TODAY, "P001")[0]
    assert len(st.clients) == 40
    p = st.last_month_payout(TODAY)
    assert p.gross_brokerage == D("120000") and p.net == D("70560.00")


# --- research -----------------------------------------------------------------------------

NOTE = research.NoteFields("Zenith Steel Ltd: BUY", "BUY", D("700"), D("560"), "Analyst Rao",
                           "RA-DEMO-0001 (fictional placeholder)")


def test_template_versions_pass():
    for ch, text in research.build_versions(NOTE).items():
        assert research.verify_version(text, NOTE) == [], ch


def test_altered_target_blocked():
    v = research.build_versions(NOTE)["whatsapp"].replace("₹700", "₹750")
    issues = research.verify_version(v, NOTE)
    assert any("750" in i for i in issues) and any("target" in i for i in issues)


def test_changed_rating_and_missing_disclaimer_blocked():
    v = research.build_versions(NOTE)["sms"]
    assert research.verify_version(v.replace("BUY", "SELL"), NOTE)
    assert research.verify_version(v.replace(research.disclaimer(), ""), NOTE)


def test_distribution_filter_and_block(session):
    n = session.execute(select(ResearchNote).where(ResearchNote.status == "approved")).scalars().first()
    recipients = m5.distribution_list(session, n)
    assert recipients and all(c.research_opt_in and c.risk_profile in n.suitable_risk_profiles
                              and c.account_status == "active" for c in recipients)
    bad = m5.versions(session, n) | {"sms": "Buy now, target ₹99,999!"}
    with pytest.raises(ValueError):
        m5.distribute(session, n, bad, get_user("research"))
    assert n.status == "approved"
    with pytest.raises(PermissionError):
        m5.distribute(session, n, m5.versions(session, n), get_user("support"))
    sent = m5.distribute(session, n, m5.versions(session, n), get_user("research"))
    assert sent == len(recipients) and n.status == "distributed"
    assert session.execute(select(func.count()).select_from(Distribution).where(
        Distribution.note_id == n.note_id)).scalar_one() == sent


# --- renewals -----------------------------------------------------------------------------

def test_reminder_stages():
    due = date(2026, 12, 10)
    assert renewals.reminder_stage(date(2026, 12, 7), due) == 7   # 3 days before
    assert renewals.reminder_stage(date(2026, 11, 10), due) == 30
    assert renewals.reminder_stage(date(2026, 12, 9), due) == 1
    assert renewals.reminder_stage(date(2026, 11, 1), due) is None
    assert renewals.reminder_stage(date(2026, 12, 11), due) is None
    assert renewals.nps_shortfall(D("400")) == D("600")


def test_meera_fd_alert_and_renewal_outcome(session):
    run_for_date(session, TODAY)
    a = session.execute(select(Alert).where(Alert.client_id == "C00008",
                                            Alert.alert_type == "renewal_reminder")).scalar_one()
    assert a.facts["days_left"] == 3 and a.facts["stage"] == 7 and a.severity == "warning"
    d = session.execute(select(Draft).where(Draft.alert_id == a.alert_id)).scalar_one()
    assert d.grounding_passed and "₹2,00,000" in d.body and "10 December" in d.body
    clock.set_today(session, date(2026, 12, 10))
    run_for_date(session, date(2026, 12, 10))
    o = session.execute(select(Outcome).where(Outcome.alert_id == a.alert_id)).scalar_one()
    assert o.outcome_type == "renewal_done"


def test_every_draft_grounded_full_job(session):
    run_for_date(session, TODAY)
    total = session.execute(select(func.count()).select_from(Draft)).scalar_one()
    bad = session.execute(select(func.count()).select_from(Draft).where(Draft.grounding_passed.is_(False))).scalar_one()
    assert total > 100 and bad == 0
