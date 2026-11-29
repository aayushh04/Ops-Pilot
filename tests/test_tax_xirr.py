from datetime import date
from decimal import Decimal as D

import pytest

from opspilot.core.rules import tax
from opspilot.core.rules.xirr import xirr


def test_fifo_spec_case():
    """Spec: buy 100 @10 (2025-01-10), buy 100 @12 (2026-03-01), sell 150 @15 (2026-12-01)."""
    realised, lots = tax.fifo([
        tax.Txn(date(2025, 1, 10), "buy", D(100), D(10)),
        tax.Txn(date(2026, 3, 1), "buy", D(100), D(12)),
        tax.Txn(date(2026, 12, 1), "sell", D(150), D(15)),
    ])
    lt = [g for g in realised if g.term == "long"]
    stg = [g for g in realised if g.term == "short"]
    assert sum(g.gain for g in lt) == D("500") and sum(g.units for g in lt) == 100
    assert sum(g.gain for g in stg) == D("150") and sum(g.units for g in stg) == 50
    assert len(lots) == 1 and lots[0].units == 50 and lots[0].price == 12


def test_fifo_oversell_raises():
    with pytest.raises(ValueError):
        tax.fifo([tax.Txn(date(2026, 1, 1), "sell", D(1), D(1))])


def test_long_term_boundary():
    buy = date(2025, 12, 7)
    assert not tax.is_long_term(buy, date(2026, 12, 7))  # exactly 12 months: not more than 12
    assert tax.is_long_term(buy, date(2026, 12, 8))


def test_tax_year():
    assert tax.tax_year_label(date(2026, 12, 7)) == "2026-27"
    assert tax.tax_year_start(date(2027, 3, 31)) == date(2026, 4, 1)
    assert tax.tax_year_end(date(2026, 4, 1)) == date(2027, 3, 31)


def test_neha_harvest():
    n = tax.ltcg_harvest(D("40000"), D("110000"))
    assert n.headroom == D("85000") and n.harvestable == D("85000")
    n2 = tax.ltcg_harvest(D("130000"), D("50000"))
    assert n2.headroom == 0 and n2.harvestable == 0
    n3 = tax.ltcg_harvest(D("0"), D("20000"))
    assert n3.harvestable == D("20000")


def test_unrealised_counts_only_long_term_gainers():
    today = date(2026, 12, 7)
    lots = [tax.Lot(date(2024, 1, 1), D(10), D(100)),   # LT gain 10 x 60 = 600
            tax.Lot(date(2024, 1, 1), D(10), D(200)),   # LT loss: ignored
            tax.Lot(date(2026, 6, 1), D(10), D(50))]    # short-term: ignored
    assert tax.unrealised_long_term_gain(lots, D(160), today) == D("600")


def test_equity_tax():
    t = tax.equity_tax(D("100000"), D("225000"))
    assert t.stcg_tax == D("20000.00")            # 20% of 1,00,000
    assert t.ltcg_exempt == D("125000.00")
    assert t.ltcg_taxable == D("100000.00")
    assert t.ltcg_tax == D("12500.00")            # 12.5% of 1,00,000 above the exemption
    assert t.cess == D("1300.00")                 # 4% of 32,500
    assert t.total == D("33800.00")


def test_add_months_end_of_month():
    assert tax.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert tax.add_months(date(2023, 12, 5), 36) == date(2026, 12, 5)


def test_xirr_simple_year():
    r = xirr([(date(2019, 1, 1), -1000), (date(2020, 1, 1), 1100)])
    assert r == pytest.approx(0.10, abs=1e-6)


def test_xirr_excel_reference_case():
    # The example from the Excel XIRR documentation: 37.336%
    flows = [(date(2008, 1, 1), -10000), (date(2008, 3, 1), 2750), (date(2008, 10, 30), 4250),
             (date(2009, 2, 15), 3250), (date(2009, 4, 1), 2750)]
    assert xirr(flows) == pytest.approx(0.373362535, abs=1e-6)


def test_xirr_negative_return_and_sip():
    assert xirr([(date(2025, 1, 1), -1000), (date(2026, 1, 1), 900)]) == pytest.approx(-0.10, abs=1e-6)
    sip = [(date(2026, m, 5), -5000) for m in range(1, 13)] + [(date(2026, 12, 31), 62000)]
    r = xirr(sip)
    # ₹2,000 gain on ₹60,000 invested for ~6 months on average: roughly 6-7% a year
    assert r is not None and 0.05 < r < 0.08
    npv = sum(a / (1 + r) ** ((d - sip[0][0]).days / 365) for d, a in sip)
    assert abs(npv) < 1e-4  # the defining property of XIRR


def test_xirr_bad_input():
    assert xirr([(date(2025, 1, 1), -1000)]) is None
    assert xirr([(date(2025, 1, 1), 1000), (date(2026, 1, 1), 1000)]) is None


def test_xirr_bisection_fallback(monkeypatch):
    """Force Newton to fail (zero derivative) and check bisection still finds 10%."""
    from opspilot.core.rules import xirr as mod

    monkeypatch.setattr(mod, "_dnpv", lambda rate, flows: 0.0)
    r = mod.xirr([(date(2019, 1, 1), -1000), (date(2020, 1, 1), 1100)])
    assert r == pytest.approx(0.10, abs=1e-6)
