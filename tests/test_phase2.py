"""Phase 2: RMS and back office. Exact spec cases plus the Amit/Arjun golden checks."""

from datetime import date, datetime
from decimal import Decimal as D

from sqlalchemy import select

from opspilot.core import clock
from opspilot.core.formatting import IST
from opspilot.core.models import Alert, Draft, Outcome
from opspilot.core.reports.client_statement import build_statement, bulk_statements_zip
from opspilot.core.rules import back_office as bo
from opspilot.core.rules import rms
from opspilot.jobs.run_daily import run_for_date
from opspilot.modules import back_office as m7
from opspilot.modules import rms as m2

TODAY = date(2026, 12, 7)


# --- exact spec cases --------------------------------------------------------------------

def test_amit_penalty_exact():
    usable = rms.usable_margin(D("180500"), D("0"))
    short = rms.shortfall(D("185000"), usable)
    assert short == D("4500")
    p = rms.penalty(short, D("185000"))
    assert p.shortfall_pct == D("2.43") and p.rate_pct == D("0.5")
    assert (p.penalty, p.gst, p.total) == (D("22.50"), D("4.05"), D("26.55"))


def test_fifty_percent_cash_rule_exact():
    usable = rms.usable_margin(D("60000"), D("150000"))
    assert usable == D("120000")
    short = rms.shortfall(D("185000"), usable)
    assert short == D("65000")
    p = rms.penalty(short, D("185000"))
    assert p.shortfall_pct == D("35.14") and p.rate_pct == D("1.0")
    assert (p.penalty, p.gst, p.total) == (D("650.00"), D("117.00"), D("767.00"))


def test_peak_margin():
    assert rms.peak_margin([D(150000), D(185000), D(170000), D(160000)]) == D(185000)


def test_large_amount_rule():
    p = rms.penalty(D("120000"), D("5000000"))  # 2.4% but >= 1 lakh -> 1%
    assert p.rate_pct == D("1.0")


def test_escalation_after_third_consecutive_day():
    assert rms.penalty(D("4500"), D("185000"), consecutive_days=3).rate_pct == D("0.5")
    p4 = rms.penalty(D("4500"), D("185000"), consecutive_days=4)
    assert p4.rate_pct == D("5.0") and p4.penalty == D("225.00") and p4.total == D("265.50")


def test_escalation_after_fifth_day_in_month():
    assert rms.penalty(D("4500"), D("185000"), 1, days_in_month=5).rate_pct == D("0.5")
    assert rms.penalty(D("4500"), D("185000"), 1, days_in_month=6).rate_pct == D("5.0")


def test_consecutive_days():
    hist = [(date(2026, 12, 1), True), (date(2026, 12, 2), False), (date(2026, 12, 3), True),
            (date(2026, 12, 4), True)]
    assert rms.consecutive_shortfall_days(hist) == 2


def test_big_move_exemption():
    closes = [(date(2026, 11, 17), D("25600")), (date(2026, 11, 18), D("24730")),
              (date(2026, 11, 19), D("24700"))]
    big = rms.big_move_days(closes)
    assert big == {date(2026, 11, 18)}  # -3.4%
    tdays = [date(2026, 11, 18), date(2026, 11, 19), date(2026, 11, 20)]
    assert rms.big_move_exempt(date(2026, 11, 18), date(2026, 11, 18), tdays, big)  # T
    assert rms.big_move_exempt(date(2026, 11, 19), date(2026, 11, 18), tdays, big)  # T+1
    assert not rms.big_move_exempt(date(2026, 11, 20), date(2026, 11, 18), tdays, big)  # T+2
    assert not rms.big_move_exempt(date(2026, 11, 19), date(2026, 11, 19), tdays, big)
    p = rms.penalty(D("4500"), D("185000"), exempt=True)
    assert p.exempt and p.total == 0


def test_priority_and_mtm():
    assert rms.squareoff_priority(D("2.43"), 1, D("0"), D("185000")) == 12
    assert rms.squareoff_priority(D("60"), 4, D("-50000"), D("185000")) == 100
    assert rms.mtm_loss_urgent(D("-80000"), D("100000"))
    assert not rms.mtm_loss_urgent(D("-79999"), D("100000"))


def test_expiry_stage():
    exp = date(2026, 12, 29)
    assert rms.expiry_stage(date(2026, 12, 7), exp) == "month"
    assert rms.expiry_stage(date(2026, 12, 28), exp) == "week"
    assert rms.expiry_stage(date(2026, 11, 30), exp) is None
    assert rms.expiry_stage(date(2026, 12, 30), exp) is None


def test_contract_note_sla():
    trade = date(2026, 12, 3)
    deadline = bo.contract_note_deadline(trade)
    assert deadline == datetime(2026, 12, 4, 15, 30, tzinfo=IST)
    now = datetime(2026, 12, 7, 8, 0, tzinfo=IST)
    assert not bo.contract_note_late(trade, datetime(2026, 12, 3, 21, 0, tzinfo=IST), now)
    assert bo.contract_note_late(trade, None, now)
    assert bo.contract_note_late(trade, datetime(2026, 12, 5, 9, 0, tzinfo=IST), now)
    assert not bo.contract_note_late(date(2026, 12, 4), None, datetime(2026, 12, 5, 8, 0, tzinfo=IST))


def test_payout_delay():
    req = datetime(2026, 12, 3, 10, 30, tzinfo=IST)
    assert bo.payout_delayed(req, None, datetime(2026, 12, 7, 8, 0, tzinfo=IST))
    assert not bo.payout_delayed(req, None, datetime(2026, 12, 4, 20, 0, tzinfo=IST))
    fri = datetime(2026, 12, 4, 11, 0, tzinfo=IST)  # due end of Monday
    assert not bo.payout_delayed(fri, None, datetime(2026, 12, 7, 8, 0, tzinfo=IST))


def test_settlement_dates():
    assert bo.first_friday(2026, 12) == date(2026, 12, 4)
    assert bo.next_settlement_date(date(2026, 12, 7), "monthly") == date(2027, 1, 1)
    assert bo.next_settlement_date(date(2026, 12, 4), "monthly") == date(2026, 12, 4)
    assert bo.next_settlement_date(date(2026, 11, 10), "quarterly") == date(2027, 1, 1)
    assert bo.next_settlement_date(date(2027, 1, 2), "quarterly") == date(2027, 4, 2)


# --- golden ------------------------------------------------------------------------------

def test_golden_phase2(session):
    run_for_date(session, TODAY)
    a = session.execute(select(Alert).where(Alert.client_id == "C00003",
                                            Alert.alert_type == "margin_shortfall")).scalar_one()
    assert D(a.facts["shortfall"]) == D("4500") and D(a.facts["penalty_total"]) == D("26.55")
    d = session.execute(select(Draft).where(Draft.alert_id == a.alert_id)).scalar_one()
    assert d.grounding_passed and "₹4,500" in d.body and "₹26.55" in d.body

    arjun = session.execute(select(Alert).where(Alert.client_id == "C00009",
                                                Alert.alert_type == "stock_future_expiry")).scalar_one()
    assert arjun.facts["quantity"] == 2200 and arjun.facts["stage"] == "month"
    ad = session.execute(select(Draft).where(Draft.alert_id == arjun.alert_id)).scalar_one()
    assert ad.grounding_passed and "physically settled" in ad.body

    assert len(m7.delayed_payouts(session, TODAY)) == 2
    assert session.execute(select(Draft).join(Alert).where(
        Alert.alert_type == "payout_delayed")).scalars().all()

    # Next day Amit's margin is covered -> shortfall resolved, value = penalty avoided
    clock.set_today(session, date(2026, 12, 8))
    run_for_date(session, date(2026, 12, 8))
    o = session.execute(select(Outcome).where(Outcome.alert_id == a.alert_id)).scalar_one()
    assert o.outcome_type == "shortfall_resolved" and o.value == D("26.55")


def test_amit_in_shortfall_table(session):
    rows = m2.shortfalls(session, TODAY)
    amit = next(r for r in rows if r.client.client_id == "C00003")
    assert amit.m.peak_required == D("185000") and amit.consecutive == 1


def test_capital_gains_statement_matches_fifo(session):
    cg = m7.capital_gains(session, "C00004", TODAY)
    assert cg.tax_year == "2026-27"
    assert cg.equity_ltcg == D("40000") and cg.equity_stcg == 0
    assert cg.equity_tax.ltcg_taxable == 0 and cg.equity_tax.total == 0  # under the exemption
    pdf = build_statement(session, "C00004", TODAY)
    assert pdf[:4] == b"%PDF"
    z = bulk_statements_zip(session, ["C00001", "C00004"], TODAY)
    assert z[:2] == b"PK"
