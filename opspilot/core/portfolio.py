"""Mutual fund portfolio analytics as of simulated today (used by M3, the PDF and Client 360).

- Holdings: FIFO lots per scheme from the transaction history up to today.
- Invested amount = cost of the units still held (FIFO), so "absolute return" compares what
  the remaining units cost with what they are worth today.
- XIRR uses every cash flow (purchases negative, redemptions positive) plus today's value.
- Regular-plan cost: a distributor sells *regular* plans, whose expense ratio (TER) includes
  the distributor's trail commission. The same portfolio in the *direct* plan costs less. We
  show the yearly difference in rupees so the client sees the cost transparently.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from opspilot.core.config import rule
from opspilot.core.formatting import money
from opspilot.core.models import Client, MfNav, MfScheme, MfTransaction
from opspilot.core.rules import tax
from opspilot.core.rules.mf_sip import elss_unlock_date, yearly_ter_cost
from opspilot.core.rules.xirr import xirr

SELL_TYPES = ("redemption", "switch_out")


def nav_map(session: Session, today: date) -> dict[str, Decimal]:
    """Latest NAV on or before today for every scheme."""
    latest = (select(MfNav.scheme_code, func.max(MfNav.date).label("d"))
              .where(MfNav.date <= today).group_by(MfNav.scheme_code).subquery())
    rows = session.execute(select(MfNav.scheme_code, MfNav.nav).join(
        latest, (MfNav.scheme_code == latest.c.scheme_code) & (MfNav.date == latest.c.d)))
    return {code: Decimal(nav) for code, nav in rows}


def schemes(session: Session) -> dict[str, MfScheme]:
    return {s.scheme_code: s for s in session.execute(select(MfScheme)).scalars()}


def load_txns(session: Session, today: date, client_ids: list[str] | None = None
              ) -> dict[str, dict[str, list[MfTransaction]]]:
    q = select(MfTransaction).where(MfTransaction.date <= today)
    if client_ids is not None:
        q = q.where(MfTransaction.client_id.in_(client_ids))
    out: dict[str, dict[str, list[MfTransaction]]] = defaultdict(lambda: defaultdict(list))
    for t in session.execute(q.order_by(MfTransaction.date, MfTransaction.txn_id)).scalars():
        out[t.client_id][t.scheme_code].append(t)
    return out


def to_tax_txns(txns: list[MfTransaction]) -> list[tax.Txn]:
    return [tax.Txn(t.date, "sell" if t.type in SELL_TYPES else "buy", Decimal(t.units),
                    Decimal(t.nav)) for t in txns]


@dataclass
class SchemePosition:
    scheme_code: str
    name: str
    category: str
    asset_class: str
    plan: str
    units: Decimal
    nav: Decimal
    cost: Decimal
    value: Decimal
    gain: Decimal
    abs_return_pct: Decimal | None
    ter_pct: Decimal
    direct_ter_pct: Decimal | None
    ter_cost_yearly: Decimal
    direct_ter_cost_yearly: Decimal | None


@dataclass
class Portfolio:
    client_id: str
    client_name: str
    as_of: date
    positions: list[SchemePosition] = field(default_factory=list)
    invested: Decimal = Decimal("0")
    value: Decimal = Decimal("0")
    gain: Decimal = Decimal("0")
    abs_return_pct: Decimal | None = None
    xirr_pct: Decimal | None = None
    allocation: dict[str, Decimal] = field(default_factory=dict)
    by_category: dict[str, Decimal] = field(default_factory=dict)
    ter_cost_yearly: Decimal = Decimal("0")
    direct_ter_cost_yearly: Decimal = Decimal("0")
    extra_cost_regular_yearly: Decimal = Decimal("0")
    realised_this_year: list[tax.RealisedGain] = field(default_factory=list)


def pct(a: Decimal, b: Decimal) -> Decimal | None:
    return (a / b * 100).quantize(Decimal("0.01")) if b else None


def build_portfolio(session: Session, client_id: str, today: date) -> Portfolio:
    client = session.execute(select(Client).where(Client.client_id == client_id)).scalar_one()
    txns = load_txns(session, today, [client_id]).get(client_id, {})
    sch, navs = schemes(session), nav_map(session, today)
    p = Portfolio(client_id, client.name, today)
    flows: list[tuple[date, Decimal]] = []
    fy_start = tax.tax_year_start(today)
    for code, ts in txns.items():
        for t in ts:
            sign = Decimal(1) if t.type in SELL_TYPES else Decimal(-1)
            flows.append((t.date, sign * Decimal(t.amount)))
        realised, lots = tax.fifo(to_tax_txns(ts))
        p.realised_this_year += [g for g in realised if g.sell_date >= fy_start]
        units = sum((lot.units for lot in lots), Decimal(0))
        if units <= Decimal("0.0005"):
            continue
        s, nav = sch[code], navs[code]
        cost = money(sum((lot.units * lot.price for lot in lots), Decimal(0)))
        value = money(units * nav)
        direct = sch.get(s.direct_scheme_code) if s.direct_scheme_code else None
        pos = SchemePosition(
            code, s.name, s.category, s.asset_class, s.plan, units.quantize(Decimal("0.001")),
            nav, cost, value, value - cost, pct(value - cost, cost), Decimal(s.ter_pct),
            Decimal(direct.ter_pct) if direct else None, yearly_ter_cost(value, Decimal(s.ter_pct)),
            yearly_ter_cost(value, Decimal(direct.ter_pct)) if direct else None)
        p.positions.append(pos)
    p.positions.sort(key=lambda x: x.value, reverse=True)
    p.invested = sum((x.cost for x in p.positions), Decimal(0))
    p.value = sum((x.value for x in p.positions), Decimal(0))
    p.gain = p.value - p.invested
    p.abs_return_pct = pct(p.gain, p.invested)
    if p.value > 0:
        r = xirr(flows + [(today, p.value)])
        p.xirr_pct = Decimal(str(round(r * 100, 2))) if r is not None else None
    for x in p.positions:
        p.allocation[x.asset_class] = p.allocation.get(x.asset_class, Decimal(0)) + x.value
        p.by_category[x.category] = p.by_category.get(x.category, Decimal(0)) + x.value
    p.ter_cost_yearly = sum((x.ter_cost_yearly for x in p.positions), Decimal(0))
    p.direct_ter_cost_yearly = sum((x.direct_ter_cost_yearly or x.ter_cost_yearly
                                    for x in p.positions), Decimal(0))
    p.extra_cost_regular_yearly = p.ter_cost_yearly - p.direct_ter_cost_yearly
    return p


@dataclass(frozen=True)
class HarvestRow:
    client_id: str
    note: tax.HarvestNote


def tax_harvest_all(session: Session, today: date, client_ids: list[str] | None = None
                    ) -> list[HarvestRow]:
    """LTCG harvesting headroom per client, from *equity* mutual fund lots.

    Realised LTCG = long-term gains on equity-fund units sold since 1 April. Stocks are not
    included because the demo holdings snapshot has no purchase dates.
    """
    sch, navs = schemes(session), nav_map(session, today)
    fy_start = tax.tax_year_start(today)
    out = []
    for cid, by_scheme in load_txns(session, today, client_ids).items():
        realised_lt, unrealised = Decimal(0), Decimal(0)
        for code, ts in by_scheme.items():
            if sch[code].asset_class != "equity":
                continue
            realised, lots = tax.fifo(to_tax_txns(ts))
            realised_lt += sum((g.gain for g in realised
                                if g.term == "long" and g.sell_date >= fy_start), Decimal(0))
            unrealised += tax.unrealised_long_term_gain(lots, navs[code], today)
        if unrealised > 0:
            out.append(HarvestRow(cid, tax.ltcg_harvest(realised_lt, unrealised)))
    return out


def harvest_notes_due(session: Session, today: date, client_ids: list[str] | None = None
                      ) -> list[HarvestRow]:
    """Clients worth an internal RM note: LTCG already booked this year and enough headroom."""
    min_amt = Decimal(str(rule("tax.harvest_note_min_amount")))
    return [r for r in tax_harvest_all(session, today, client_ids)
            if r.note.realised_ltcg > 0 and r.note.harvestable >= min_amt]


@dataclass(frozen=True)
class ElssUnlock:
    client_id: str
    scheme_code: str
    scheme_name: str
    instalment_date: date
    unlock_date: date
    units: Decimal
    value: Decimal


def elss_unlocks(session: Session, today: date, days: int = 30,
                 client_ids: list[str] | None = None) -> list[ElssUnlock]:
    """ELSS instalments (still held, FIFO) whose 3-year lock-in ends in the next `days` days."""
    sch, navs = schemes(session), nav_map(session, today)
    elss = {c for c, s in sch.items() if s.category == "elss"}
    out = []
    for cid, by_scheme in load_txns(session, today, client_ids).items():
        for code, ts in by_scheme.items():
            if code not in elss:
                continue
            _, lots = tax.fifo(to_tax_txns(ts))
            for lot in lots:
                u = elss_unlock_date(lot.buy_date)
                if today <= u <= date.fromordinal(today.toordinal() + days):
                    out.append(ElssUnlock(cid, code, sch[code].name, lot.buy_date, u,
                                          lot.units.quantize(Decimal("0.001")),
                                          money(lot.units * navs[code])))
    return sorted(out, key=lambda e: (e.unlock_date, e.client_id))
