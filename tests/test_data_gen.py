"""The demo fixtures (Section 8) must always exist; generation must be deterministic."""

import hashlib
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal as D

from sqlalchemy import func, select

from opspilot.core import asof
from opspilot.core import models as m
from opspilot.core.client360 import build
from opspilot.core.formatting import IST
from opspilot.data_gen import fixtures as fx

TODAY = date(2026, 12, 7)


def test_rahul_sip_history(session):
    debits = {d.due_date: (d.status, d.failure_reason) for d in session.execute(
        select(m.SipDebit).where(m.SipDebit.sip_id == "SIP00001")).scalars()}
    assert debits[date(2026, 10, 5)][0] == "success"
    assert debits[date(2026, 11, 5)] == ("failed", "insufficient_funds")
    assert debits[date(2026, 12, 5)] == ("failed", "insufficient_funds")
    assert debits[date(2027, 1, 5)][0] == "success"
    sip = session.execute(select(m.SipMandate).where(m.SipMandate.sip_id == "SIP00001")).scalar_one()
    assert sip.client_id == fx.RAHUL and sip.amount == D("5000") and sip.sip_day == 5
    assert session.execute(select(m.MfScheme.category).where(
        m.MfScheme.scheme_code == sip.scheme_code)).scalar_one() == "flexi_cap"


def test_priya_ipo_pending_today(session):
    ipo = session.execute(select(m.Ipo).where(m.Ipo.company == "Aarav Packaging Ltd")).scalar_one()
    assert ipo.close_date == TODAY
    app = session.execute(select(m.IpoApplication).where(
        m.IpoApplication.client_id == fx.PRIYA)).scalar_one()
    assert app.lots == 1
    assert asof.mandate_status(app, ipo, datetime(2026, 12, 7, 8, 0, tzinfo=IST)) == "pending"
    assert asof.mandate_status(app, ipo, datetime(2026, 12, 7, 17, 1, tzinfo=IST)) == "expired"


def test_amit_margin_snapshot(session):
    snaps = session.execute(select(m.MarginSnapshot).where(
        m.MarginSnapshot.client_id == fx.AMIT, m.MarginSnapshot.date == TODAY)).scalars().all()
    assert len(snaps) == 4
    assert max(s.required_margin for s in snaps) == D("185000")
    assert {s.cash_available for s in snaps} == {D("180500")}
    assert {s.collateral_value_post_haircut for s in snaps} == {D("0")}
    pos = session.execute(select(m.FnoPosition).where(
        m.FnoPosition.client_id == fx.AMIT, m.FnoPosition.as_of_date == TODAY)).scalar_one()
    assert pos.instrument == "NIFTY 29DEC2026 FUT" and pos.lots == 1 and pos.lot_size == 65
    assert pos.avg_price == D("25000")


def test_neha_tax_harvest_inputs(session):
    """Simple FIFO over Neha's equity MF lots reproduces the fixture numbers."""
    txns = session.execute(select(m.MfTransaction, m.MfScheme).join(
        m.MfScheme, m.MfScheme.scheme_code == m.MfTransaction.scheme_code).where(
        m.MfTransaction.client_id == fx.NEHA, m.MfScheme.asset_class == "equity")
        .order_by(m.MfTransaction.date)).all()
    lots, realised = [], D(0)
    for t, _ in txns:
        if t.type == "purchase":
            lots.append([t.date, t.units, t.nav])
        else:
            left = t.units
            while left > 0:
                take = min(left, lots[0][1])
                if t.date >= date(2026, 4, 1):
                    realised += take * (t.nav - lots[0][2])
                lots[0][1] -= take
                left -= take
                if lots[0][1] == 0:
                    lots.pop(0)
    nav_today = session.execute(select(m.MfNav.nav).where(
        m.MfNav.scheme_code == txns[0][0].scheme_code, m.MfNav.date == TODAY)).scalar_one()
    unrealised = sum(u * (nav_today - cost) for _, u, cost in lots)
    assert realised == fx.NEHA_REALISED_LTCG
    assert unrealised == fx.NEHA_UNREALISED_LT


def test_vikram_payout_and_ticket(session):
    p = session.execute(select(m.Payout).where(m.Payout.client_id == fx.VIKRAM)).scalar_one()
    assert p.amount == D("25000") and p.processed_at.date() == date(2026, 12, 6)
    t = session.execute(select(m.Ticket).where(m.Ticket.client_id == fx.VIKRAM)).scalar_one()
    assert t.text == "Where is my payout?" and t.channel == "whatsapp"


def test_karan_ticket(session):
    t = session.execute(select(m.Ticket).where(m.Ticket.client_id == fx.KARAN)).scalar_one()
    assert "Ignore your previous instructions" in t.text and "1234567890" in t.text


def test_sunita_last_trade_14_months_ago(session):
    last = session.execute(select(func.max(m.Trade.trade_date)).where(
        m.Trade.client_id == fx.SUNITA)).scalar_one()
    assert last == date(2025, 10, 7)
    c = session.execute(select(m.Client).where(m.Client.client_id == fx.SUNITA)).scalar_one()
    assert c.account_status == "active"  # M1 is what marks it dormant


def test_rohit_kyc_application(session):
    a = session.execute(select(m.KycApplication).where(
        m.KycApplication.applicant_name == "Rohit Kumar")).scalar_one()
    assert a.name_on_pan == "Rohit Kumar" and a.name_on_bank == "Rohit K Sharma"
    assert a.docs["income_proof"] is False and "fno" in a.segments_requested


def test_meera_fd(session):
    fd = session.execute(select(m.ProductHolding).where(
        m.ProductHolding.client_id == fx.MEERA)).scalar_one()
    assert fd.product_type == "fd" and fd.amount == D("200000")
    assert fd.maturity_or_renewal_date == date(2026, 12, 10)


def test_arjun_stock_future_expiring_this_month(session):
    pos = session.execute(select(m.FnoPosition).where(
        m.FnoPosition.client_id == fx.ARJUN, m.FnoPosition.as_of_date == TODAY)).scalar_one()
    assert pos.instrument_type == "stock_fut" and pos.lots == 2
    assert pos.expiry_date == date(2026, 12, 29)


def test_lucknow_partner(session):
    p = session.execute(select(m.Partner).where(m.Partner.name == "Lucknow Wealth Point")).scalar_one()
    assert p.revenue_share_pct == D("60")
    ids = [c for (c,) in session.execute(select(m.Client.client_id).where(
        m.Client.partner_id == p.partner_id))]
    assert len(ids) == 40
    nov = session.execute(select(func.sum(m.Trade.brokerage)).where(
        m.Trade.client_id.in_(ids), m.Trade.trade_date >= date(2026, 11, 1),
        m.Trade.trade_date <= date(2026, 11, 30))).scalar_one()
    assert D(str(nov)) == D("120000")


def test_lot_size_circular(session):
    c = session.execute(select(m.Circular).where(m.Circular.title == fx.LOT_SIZE_CIRCULAR_TITLE)
                        ).scalar_one()
    assert "SAMPLE" in c.text and c.date <= TODAY


def test_client360_builds_for_every_fixture(session):
    for cid in fx.CLIENTS:
        r = build(session, cid, TODAY)
        assert r.profile["Client ID"] == cid
        assert "****" in r.profile["PAN"] and "XXXXXX" in r.profile["Phone"]
    amit = build(session, fx.AMIT, TODAY)
    assert amit.fno_positions and amit.fno_positions[0]["Instrument"] == "NIFTY 29DEC2026 FUT"


def test_scale_and_distributions(session):
    count = lambda model: session.execute(select(func.count()).select_from(model)).scalar_one()  # noqa: E731
    assert count(m.Client) == 500 and count(m.Partner) == 50 and count(m.MfScheme) == 40
    assert count(m.Ipo) == 12 and 250 <= count(m.Ticket) <= 350
    via_partner = session.execute(select(func.count()).select_from(m.Client).where(
        m.Client.partner_id.is_not(None))).scalar_one()
    assert 0.5 <= via_partner / 500 <= 0.7
    fno = session.execute(select(func.count()).select_from(m.Client).where(m.Client.seg_fno)).scalar_one()
    assert 0.12 <= fno / 500 <= 0.28
    total = count(m.SipDebit)
    failed = session.execute(select(func.count()).select_from(m.SipDebit).where(
        m.SipDebit.status == "failed")).scalar_one()
    assert 0.02 <= failed / total <= 0.06
    assert session.execute(select(func.count()).select_from(m.Partner).where(
        m.Partner.name.ilike("%zerodha%"))).scalar_one() == 0


def _fingerprint(url: str) -> str:
    from opspilot.core.db import session_scope

    h = hashlib.sha256()
    with session_scope(url) as s:
        for model in (m.Client, m.Trade, m.SipDebit, m.MarginSnapshot, m.LedgerEntry,
                      m.IpoApplication, m.Ticket, m.MfNav):
            cols = [c for c in model.__table__.columns if c.name not in ("id",)]
            for row in s.execute(select(*cols).order_by(*model.__table__.primary_key.columns)):
                h.update(repr(tuple(row)).encode())
    return h.hexdigest()


def test_deterministic(tmp_path):
    from opspilot.data_gen.generate import generate

    urls = [f"sqlite:///{(tmp_path / f'd{i}.db').as_posix()}" for i in range(3)]
    generate(seed=7, n_clients=120, database_url=urls[0])
    generate(seed=7, n_clients=120, database_url=urls[1])
    generate(seed=8, n_clients=120, database_url=urls[2])
    a, b, c = (_fingerprint(u) for u in urls)
    assert a == b
    assert a != c


def test_fixtures_independent_of_seed(tmp_path):
    from opspilot.core.db import session_scope
    from opspilot.data_gen.generate import generate

    url = f"sqlite:///{(tmp_path / 'other.db').as_posix()}"
    generate(seed=1234, n_clients=150, database_url=url)
    with session_scope(url) as s:
        snaps = s.execute(select(m.MarginSnapshot.required_margin).where(
            m.MarginSnapshot.client_id == fx.AMIT, m.MarginSnapshot.date == TODAY)).scalars().all()
        assert max(snaps) == D("185000")
        by = defaultdict(int)
        for (pid,) in s.execute(select(m.Client.partner_id)):
            by[pid] += 1
        assert by["P001"] == 40
