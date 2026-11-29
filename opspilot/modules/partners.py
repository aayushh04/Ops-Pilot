"""M8 Partner Desk: partner metrics, monthly payout, inactive clients, onboarding checklist."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from opspilot.core import asof
from opspilot.core.config import rule
from opspilot.core.models import Client, Partner, SipDebit, SipMandate, Trade
from opspilot.core.portfolio import load_txns, nav_map
from opspilot.core.rules import partners as r
from opspilot.core.rules.tax import add_months
from opspilot.core.schemas import AlertIn
from opspilot.data_gen.generate import hash_str
from opspilot.jobs.registry import ModuleJob, register

MODULE = "M8"
PAGE = "pages/17_Partner_Desk.py"


def month_start(d: date) -> date:
    return d.replace(day=1)


def prev_month(d: date) -> date:
    return add_months(month_start(d), -1)


@dataclass
class PartnerStats:
    partner: Partner
    clients: list[Client] = field(default_factory=list)
    active_clients: int = 0
    brokerage_by_month: dict[date, Decimal] = field(default_factory=dict)
    mf_aum: Decimal = Decimal(0)
    sip_book: Decimal = Decimal(0)
    new_clients_ytd: int = 0
    inactive: list[Client] = field(default_factory=list)

    def last_month_payout(self, today: date) -> r.PartnerPayout:
        gross = self.brokerage_by_month.get(prev_month(today), Decimal(0))
        return r.payout(gross, Decimal(self.partner.revenue_share_pct))


def monthly_brokerage(session: Session, client_ids: list[str], start: date, end: date) -> dict[date, Decimal]:
    out: dict[date, Decimal] = defaultdict(Decimal)
    for d, b in session.execute(select(Trade.trade_date, Trade.brokerage).where(
            Trade.client_id.in_(client_ids), Trade.trade_date >= start, Trade.trade_date <= end)):
        out[month_start(d)] += Decimal(b)
    return dict(out)


def stats(session: Session, today: date, partner_id: str | None = None) -> list[PartnerStats]:
    q = select(Partner).order_by(Partner.partner_id)
    if partner_id:
        q = q.where(Partner.partner_id == partner_id)
    partners = list(session.execute(q).scalars())
    clients_by: dict[str, list[Client]] = defaultdict(list)
    for c in session.execute(select(Client).where(Client.partner_id.is_not(None))).scalars():
        clients_by[c.partner_id].append(c)
    all_ids = [c.client_id for cs in clients_by.values() for c in cs]
    since = today - timedelta(days=int(rule("partners.inactive_client_days")))
    traded = set(session.execute(select(Trade.client_id).where(
        Trade.trade_date > since, Trade.trade_date <= today).distinct()).scalars())
    sip_paid = set(session.execute(select(SipMandate.client_id).join(SipDebit, SipDebit.sip_id == SipMandate.sip_id)
                                   .where(SipDebit.due_date > since, SipDebit.due_date <= today,
                                          SipDebit.status == "success").distinct()).scalars())
    sips = session.execute(select(SipMandate).where(SipMandate.client_id.in_(all_ids))).scalars().all()
    navs = nav_map(session, today)
    txns = load_txns(session, today, all_ids)
    six = add_months(month_start(today), -6)
    out = []
    for p in partners:
        cs = clients_by.get(p.partner_id, [])
        ids = [c.client_id for c in cs]
        st = PartnerStats(p, cs)
        st.brokerage_by_month = monthly_brokerage(session, ids, six, today) if ids else {}
        st.inactive = [c for c in cs if c.client_id not in traded and c.client_id not in sip_paid
                       and c.account_status == "active"]
        st.active_clients = len(cs) - len(st.inactive)
        st.new_clients_ytd = sum(1 for c in cs if c.onboarding_date.year == today.year)
        st.sip_book = sum((s.amount for s in sips if s.client_id in set(ids)
                           and asof.sip_status(s, today) == "active"), Decimal(0))
        aum = Decimal(0)
        for cid in ids:
            for code, ts in txns.get(cid, {}).items():
                units = sum((Decimal(t.units) * (-1 if t.type in ("redemption", "switch_out") else 1) for t in ts),
                            Decimal(0))
                aum += units * navs.get(code, Decimal(0))
        st.mf_aum = aum.quantize(Decimal("0.01"))
        out.append(st)
    return out


def falling(st: PartnerStats, today: date) -> bool:
    last = prev_month(today)
    prior = [st.brokerage_by_month.get(add_months(last, -k), Decimal(0)) for k in (1, 2, 3)]
    return r.falling_activity(st.brokerage_by_month.get(last, Decimal(0)), prior)


def onboarding_checklist(p: Partner) -> list[tuple[str, bool]]:
    """Checklist by partner type; completion is synthetic (deterministic) for the demo."""
    items = rule("partners.onboarding_checklist").get(p.type, [])
    return [(it, p.status != "onboarding" or hash_str(p.partner_id + it) % 3 != 0) for it in items]


def check(session: Session, today: date) -> list[AlertIn]:
    out = []
    month = prev_month(today)
    for st in stats(session, today):
        if st.partner.status == "active" and falling(st, today):
            last = st.brokerage_by_month.get(month, Decimal(0))
            out.append(AlertIn(module=MODULE, alert_type="partner_falling_activity", severity="info",
                               entity_type="partner", entity_id=f"{st.partner.partner_id}:{month:%Y-%m}",
                               once=True, title=f"Falling activity · {st.partner.name}",
                               facts={"partner_name": st.partner.name, "partner_id": st.partner.partner_id,
                                      "month": month, "last_month_brokerage": last.quantize(Decimal("0.01")),
                                      "inactive_clients": len(st.inactive), "clients": len(st.clients)}))
    return out


def brief(session: Session, today: date) -> list[dict]:
    all_st = stats(session, today)
    fall = [s for s in all_st if s.partner.status == "active" and falling(s, today)]
    total = sum((s.last_month_payout(today).net for s in all_st), Decimal(0))
    from opspilot.core.formatting import format_inr_short  # noqa: PLC0415

    onboarding = sum(1 for s in all_st if s.partner.status == "onboarding")
    return [{"text": f"{len(fall)} partners with falling activity · {prev_month(today):%B} payouts "
                     f"{format_inr_short(total)} net of TDS · {onboarding} partners onboarding",
             "page": PAGE, "count": len(fall)}]


register(ModuleJob(MODULE, check, brief))
