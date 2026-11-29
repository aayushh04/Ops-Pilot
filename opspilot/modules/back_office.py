"""M7 Back Office & Statements: contract-note SLA, delayed payouts, running-account settlement,
client statements with an indicative capital-gains statement."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from opspilot.core import alerts, asof, clock, outcomes
from opspilot.core.client360 import ledger_balance
from opspilot.core.models import Alert, Client, Payout, Trade
from opspilot.core.portfolio import load_txns, schemes, to_tax_txns
from opspilot.core.rules import back_office as r
from opspilot.core.rules import tax
from opspilot.core.schemas import AlertIn
from opspilot.jobs.registry import ModuleJob, register

MODULE = "M7"
PAGE = "pages/16_Back_Office.py"
LOOKBACK_DAYS = 7


def late_contract_notes(session: Session, today: date) -> list[tuple[Trade, Client]]:
    now = clock.combine_ist(today, clock.get_sim_time(session))
    rows = session.execute(
        select(Trade, Client).join(Client, Client.client_id == Trade.client_id)
        .where(Trade.trade_date >= today - timedelta(days=LOOKBACK_DAYS), Trade.trade_date < today)
    ).all()
    return [(t, c) for t, c in rows if r.contract_note_late(t.trade_date, t.contract_note_sent_at, now)]


def delayed_payouts(session: Session, today: date) -> list[tuple[Payout, Client]]:
    now = clock.combine_ist(today, clock.get_sim_time(session))
    rows = session.execute(
        select(Payout, Client).join(Client, Client.client_id == Payout.client_id)
        .where(Payout.requested_at <= now,
               Payout.requested_at >= now - timedelta(days=30))).all()
    return [(p, c) for p, c in rows if asof.payout_status(p, now) == "requested"
            and r.payout_delayed(p.requested_at, p.processed_at, now)]


@dataclass
class SettlementRow:
    client: Client
    date: date
    balance: Decimal


def settlement_due(session: Session, today: date, rm_id: str | None = None) -> list[SettlementRow]:
    """Clients whose next settlement date is the earliest upcoming one, with credit balances."""
    q = select(Client).where(Client.account_status == "active")
    if rm_id:
        q = q.where(Client.rm_id == rm_id)
    clients = list(session.execute(q).scalars())
    if not clients:
        return []
    nxt = min(r.next_settlement_date(today, c.settlement_frequency) for c in clients)
    out = []
    for c in clients:
        if r.next_settlement_date(today, c.settlement_frequency) == nxt:
            bal = ledger_balance(session, c.client_id, today)
            if bal > 0:
                out.append(SettlementRow(c, nxt, bal))
    return sorted(out, key=lambda x: -x.balance)


@dataclass
class CapitalGains:
    tax_year: str
    rows: list[dict]
    equity_stcg: Decimal
    equity_ltcg: Decimal
    debt_gains: Decimal
    equity_tax: tax.EquityTax


def capital_gains(session: Session, client_id: str, today: date) -> CapitalGains:
    """Realised gains on mutual fund units sold this tax year, matched FIFO.

    Equity funds: short/long-term at equity rates with the ₹1.25 lakh LTCG exemption.
    Debt funds (bought after 1 Apr 2023): taxed at the investor's slab rate.
    Share trades are not included: the demo trade data has no complete lot history.
    """
    sch = schemes(session)
    fy_start = tax.tax_year_start(today)
    rows, stcg, ltcg, debt = [], Decimal(0), Decimal(0), Decimal(0)
    for code, ts in load_txns(session, today, [client_id]).get(client_id, {}).items():
        realised, _ = tax.fifo(to_tax_txns(ts))
        s = sch[code]
        for g in realised:
            if g.sell_date < fy_start:
                continue
            if s.asset_class == "equity":
                kind = "Equity LTCG" if g.term == "long" else "Equity STCG"
                if g.term == "long":
                    ltcg += g.gain
                else:
                    stcg += g.gain
            else:
                kind = "Debt / hybrid (taxed at your slab rate)"
                debt += g.gain
            rows.append({"Scheme": s.name, "Bought": g.buy_date, "Sold": g.sell_date,
                         "Units": g.units.quantize(Decimal("0.001")), "Buy NAV": g.buy_price,
                         "Sell NAV": g.sell_price, "Gain": g.gain, "Type": kind})
    return CapitalGains(tax.tax_year_label(today), rows, stcg, ltcg, debt, tax.equity_tax(stcg, ltcg))


def check(session: Session, today: date) -> list[AlertIn]:
    out = []
    for t, c in late_contract_notes(session, today):
        out.append(AlertIn(
            module=MODULE, alert_type="contract_note_late", severity="warning", entity_type="trade",
            entity_id=t.trade_id, client_id=c.client_id, once=True,
            title=f"Contract note for {t.trade_id} ({t.trade_date:%d %b}) not sent within "
                  f"24h · {c.name}",
            facts={"client_name": c.name, "trade_id": t.trade_id, "trade_date": t.trade_date,
                   "sent_at": t.contract_note_sent_at}))
    for p, c in delayed_payouts(session, today):
        out.append(AlertIn(
            module=MODULE, alert_type="payout_delayed", severity="high", entity_type="payout",
            entity_id=p.payout_id, client_id=c.client_id, once=True,
            title=f"Payout {p.payout_id} of {p.amount} not processed after 1 working day · {c.name}",
            facts={"client_name": c.name, "client_id": c.client_id, "payout_id": p.payout_id,
                   "amount": p.amount, "requested_on": p.requested_at.date()}))
    return out


def track_outcomes(session: Session, today: date) -> int:
    now = clock.combine_ist(today, clock.get_sim_time(session))
    for a in session.execute(select(Alert).where(
            Alert.module == MODULE, Alert.alert_type == "payout_delayed",
            Alert.status.in_(("open", "actioned")))).scalars():
        p = session.execute(select(Payout).where(Payout.payout_id == a.entity_id)).scalar_one()
        if asof.payout_status(p, now) != "requested":
            alerts.set_status(session, a, "resolved")
    return 0


def brief(session: Session, today: date) -> list[dict]:
    from opspilot.core.formatting import format_inr_short  # noqa: PLC0415

    pay = delayed_payouts(session, today)
    notes = late_contract_notes(session, today)
    st = settlement_due(session, today)
    lines = [{"text": f"{len(pay)} payouts delayed · {len(notes)} contract notes late", "page": PAGE,
              "count": len(pay) + len(notes), "severity": "high" if pay else None}]
    if st:
        lines.append({"text": f"Settlement run due {st[0].date:%a %d %b}: {len(st)} clients, "
                              f"{format_inr_short(sum(x.balance for x in st))} to return",
                      "page": PAGE, "count": len(st)})
    return lines


register(ModuleJob(MODULE, check, brief))
outcomes.register_checker(MODULE, track_outcomes)
