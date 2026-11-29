"""Client 360: everything about one client, as of simulated today, in one structure.

Pure data access (no Streamlit). Personal data is masked here, before it reaches the UI.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from opspilot.core import asof
from opspilot.core.clock import end_of_day, sim_now
from opspilot.core.formatting import mask_account, mask_email, mask_pan, mask_phone
from opspilot.core.models import (
    Alert,
    Client,
    Draft,
    FnoPosition,
    Holding,
    Ipo,
    IpoApplication,
    LedgerEntry,
    MfNav,
    MfScheme,
    MfTransaction,
    Outcome,
    Partner,
    Payout,
    ProductHolding,
    SipDebit,
    SipMandate,
    Ticket,
    Trade,
    User,
)
from opspilot.core.roles import DemoUser


@dataclass
class Client360:
    profile: dict[str, Any]
    ledger_balance: Decimal
    ledger: list[dict[str, Any]]
    holdings: list[dict[str, Any]]
    fno_positions: list[dict[str, Any]]
    mf_holdings: list[dict[str, Any]]
    sips: list[dict[str, Any]]
    ipo_applications: list[dict[str, Any]]
    products: list[dict[str, Any]]
    payouts: list[dict[str, Any]]
    tickets: list[dict[str, Any]]
    alerts: list[dict[str, Any]]
    drafts: list[dict[str, Any]]
    outcomes: list[dict[str, Any]]
    timeline: list[dict[str, Any]] = field(default_factory=list)


def search_clients(session: Session, query: str, user: DemoUser, limit: int = 50) -> list[Client]:
    q = select(Client)
    if user.own_clients_only:
        q = q.where(Client.rm_id == user.user_id)
    if query:
        like = f"%{query.strip()}%"
        q = q.where(or_(Client.name.ilike(like), Client.client_id.ilike(like)))
    return list(session.execute(q.order_by(Client.client_id).limit(limit)).scalars())


def nav_on(session: Session, scheme_code: str, d: date) -> Decimal | None:
    return session.execute(
        select(MfNav.nav).where(MfNav.scheme_code == scheme_code, MfNav.date <= d)
        .order_by(MfNav.date.desc()).limit(1)
    ).scalar_one_or_none()


def ledger_balance(session: Session, client_id: str, today: date) -> Decimal:
    bal = session.execute(
        select(LedgerEntry.running_balance)
        .where(LedgerEntry.client_id == client_id, LedgerEntry.date <= today)
        .order_by(LedgerEntry.date.desc(), LedgerEntry.entry_id.desc()).limit(1)
    ).scalar_one_or_none()
    return Decimal(bal) if bal is not None else Decimal("0")


def build(session: Session, client_id: str, today: date) -> Client360:
    c = session.execute(select(Client).where(Client.client_id == client_id)).scalar_one()
    now = sim_now(session)
    eod = end_of_day(today)
    partner = (session.execute(select(Partner).where(Partner.partner_id == c.partner_id))
               .scalar_one_or_none() if c.partner_id else None)
    rm = session.execute(select(User).where(User.user_id == c.rm_id)).scalar_one_or_none()
    last_trade = session.execute(
        select(Trade.trade_date).where(Trade.client_id == client_id, Trade.trade_date <= today)
        .order_by(Trade.trade_date.desc()).limit(1)
    ).scalar_one_or_none()

    segments = [s for s, on in (("Equity", c.seg_equity), ("F&O", c.seg_fno),
                                ("Commodity", c.seg_commodity), ("Currency", c.seg_currency),
                                ("Mutual funds", c.seg_mf)) if on]
    profile = {
        "Client ID": c.client_id, "Name": c.name, "PAN": mask_pan(c.pan),
        "Phone": mask_phone(c.phone), "Email": mask_email(c.email),
        "City": f"{c.city}, {c.state}", "Risk profile": c.risk_profile.title(),
        "Segments": ", ".join(segments), "Account status": c.account_status,
        "KYC status": c.kyc_status, "Onboarded": c.onboarding_date,
        "Last trade (as of today)": last_trade,
        "Partner": f"{partner.name} ({partner.partner_id})" if partner else "Direct client",
        "RM": rm.name if rm else c.rm_id, "Bank": c.bank_name, "Depository": c.depository,
        "Research opt-in": "Yes" if c.research_opt_in else "No",
        "Settlement frequency": c.settlement_frequency,
    }

    ledger_rows = session.execute(
        select(LedgerEntry).where(LedgerEntry.client_id == client_id, LedgerEntry.date <= today)
        .order_by(LedgerEntry.date.desc(), LedgerEntry.entry_id.desc()).limit(40)
    ).scalars().all()
    ledger = [{"Date": e.date, "Type": e.type, "Amount": e.amount, "Narration": e.narration,
               "Balance": e.running_balance} for e in ledger_rows]

    holdings = [
        {"Symbol": h.symbol, "ISIN": h.isin, "Qty": h.qty, "Avg cost": h.avg_cost, "LTP": h.ltp,
         "Value": Decimal(h.qty) * h.ltp, "Pledged": h.pledged_qty, "Haircut %": h.haircut_pct}
        for h in session.execute(select(Holding).where(Holding.client_id == client_id)).scalars()
    ]

    latest_pos_date = session.execute(
        select(FnoPosition.as_of_date).where(FnoPosition.client_id == client_id,
                                             FnoPosition.as_of_date <= today)
        .order_by(FnoPosition.as_of_date.desc()).limit(1)
    ).scalar_one_or_none()
    fno = []
    if latest_pos_date == today:
        fno = [{"Instrument": p.instrument, "Type": p.instrument_type, "Lots": p.lots,
                "Lot size": p.lot_size, "Avg price": p.avg_price,
                "Settlement price": p.settlement_price, "MTM": p.mtm, "Expiry": p.expiry_date}
               for p in session.execute(select(FnoPosition).where(
                   FnoPosition.client_id == client_id, FnoPosition.as_of_date == today)).scalars()]

    # MF holdings: units from transactions up to today, valued at today's NAV
    units: dict[str, Decimal] = defaultdict(Decimal)
    invested: dict[str, Decimal] = defaultdict(Decimal)
    for t in session.execute(select(MfTransaction).where(
            MfTransaction.client_id == client_id, MfTransaction.date <= today)).scalars():
        sign = -1 if t.type in ("redemption", "switch_out") else 1
        units[t.scheme_code] += sign * Decimal(t.units)
        invested[t.scheme_code] += sign * Decimal(t.amount)
    schemes = {s.scheme_code: s for s in session.execute(select(MfScheme)).scalars()}
    mf = []
    for code, u in units.items():
        if u <= Decimal("0.001"):
            continue
        nav = nav_on(session, code, today) or Decimal(0)
        s = schemes[code]
        mf.append({"Scheme": s.name, "Category": s.category, "Units": u.quantize(Decimal("0.001")),
                   "NAV": nav, "Current value": (u * nav).quantize(Decimal("0.01")),
                   "Net invested": invested[code].quantize(Decimal("0.01"))})

    sips = []
    for s in session.execute(select(SipMandate).where(SipMandate.client_id == client_id)).scalars():
        debits = session.execute(
            select(SipDebit).where(SipDebit.sip_id == s.sip_id, SipDebit.due_date <= today)
            .order_by(SipDebit.due_date)
        ).scalars().all()
        sips.append({"SIP": s.sip_id, "Scheme": schemes[s.scheme_code].name, "Amount": s.amount,
                     "Day": s.sip_day, "Start": s.start_date, "End": s.end_date,
                     "Status (as of today)": asof.sip_status(s, today),
                     "debits": [(d.due_date, d.status, d.failure_reason) for d in debits[-12:]]})

    ipos = {i.ipo_id: i for i in session.execute(select(Ipo)).scalars()}
    ipo_apps = []
    for a in session.execute(select(IpoApplication).where(
            IpoApplication.client_id == client_id, IpoApplication.submitted_at <= now)).scalars():
        ipo = ipos[a.ipo_id]
        status = asof.application_status(a, ipo, now)
        ipo_apps.append({
            "App": a.app_id, "Company": ipo.company, "Closes": ipo.close_date, "Lots": a.lots,
            "Amount blocked": a.amount_blocked, "UPI mandate": asof.mandate_status(a, ipo, now),
            "Status": status,
            "Allotted shares": a.allotted_shares if today >= ipo.allotment_date else None,
        })

    products = [
        {"Product": p.product_type.upper(), "Provider": p.provider,
         "Reference": mask_account(p.reference), "Amount": p.amount, "Start": p.start_date,
         "Maturity / renewal": p.maturity_or_renewal_date, "Status": p.status}
        for p in session.execute(select(ProductHolding).where(
            ProductHolding.client_id == client_id, ProductHolding.start_date <= today)).scalars()
    ]

    payouts = [
        {"Payout": p.payout_id, "Requested": p.requested_at, "Amount": p.amount,
         "Status (as of now)": asof.payout_status(p, now),
         "Processed": p.processed_at if p.processed_at and p.processed_at <= now else None}
        for p in session.execute(select(Payout).where(
            Payout.client_id == client_id, Payout.requested_at <= now)
            .order_by(Payout.requested_at.desc()).limit(20)).scalars()
    ]

    tickets = [
        {"Ticket": t.ticket_id, "Received": t.received_at, "Channel": t.channel,
         "Text": t.text, "Status": t.status, "Suspicious": "YES" if t.injection_flag else ""}
        for t in session.execute(select(Ticket).where(
            Ticket.client_id == client_id, Ticket.received_at <= eod)
            .order_by(Ticket.received_at.desc())).scalars()
    ]

    alerts = [
        {"Alert": a.alert_id, "Date": a.created_for_date, "Module": a.module,
         "Severity": a.severity, "Title": a.title, "Status": a.status}
        for a in session.execute(select(Alert).where(
            Alert.client_id == client_id, Alert.created_for_date <= today)
            .order_by(Alert.created_for_date.desc())).scalars()
    ]
    drafts = [
        {"Draft": d.draft_id, "Module": d.module, "Channel": d.channel, "Status": d.status,
         "Body": d.body}
        for d in session.execute(select(Draft).where(Draft.client_id == client_id)
                                 .order_by(Draft.draft_id.desc())).scalars()
    ]
    outcomes = [
        {"Outcome": o.outcome_type, "Date": o.recorded_for_date, "Value": o.value}
        for o, in session.execute(
            select(Outcome).join(Alert, Alert.alert_id == Outcome.alert_id)
            .where(Alert.client_id == client_id)).all()
    ]

    result = Client360(profile, ledger_balance(session, client_id, today), ledger, holdings, fno,
                       mf, sips, ipo_apps, products, payouts, tickets, alerts, drafts, outcomes)
    result.timeline = build_timeline(session, c, today, result)
    return result


def build_timeline(session: Session, c: Client, today: date, r: Client360) -> list[dict[str, Any]]:
    """Recent events across all modules, newest first."""
    ev: list[dict[str, Any]] = []
    for t in session.execute(select(Trade).where(Trade.client_id == c.client_id,
                                                 Trade.trade_date <= today)
                             .order_by(Trade.trade_date.desc()).limit(15)).scalars():
        ev.append({"date": t.trade_date, "module": "Trading",
                   "event": f"{t.side} {t.qty} {t.symbol} @ {t.price} ({t.segment})"})
    for s in r.sips:
        for d, status, reason in s["debits"][-6:]:
            ev.append({"date": d, "module": "MF & SIP",
                       "event": f"SIP {s['SIP']} debit {status}"
                                + (f" ({reason.replace('_', ' ')})" if reason else "")})
    for a in r.ipo_applications:
        ev.append({"date": a["Closes"], "module": "IPO",
                   "event": f"{a['Company']}: application {a['Status']}, mandate {a['UPI mandate']}"})
    for p in r.payouts:
        ev.append({"date": p["Requested"].date(), "module": "Back office",
                   "event": f"Payout {p['Payout']} of ₹{p['Amount']} - {p['Status (as of now)']}"})
    for t in r.tickets:
        ev.append({"date": t["Received"].date(), "module": "Support",
                   "event": f"Ticket {t['Ticket']} via {t['Channel']}: {t['Text'][:60]}"})
    for p in r.products:
        if p["Maturity / renewal"] >= today:
            ev.append({"date": p["Maturity / renewal"], "module": "Renewals",
                       "event": f"{p['Product']} with {p['Provider']} matures / renews (upcoming)"})
    for a in r.alerts:
        ev.append({"date": a["Date"], "module": a["Module"], "event": f"Alert: {a['Title']}"})
    for o in r.outcomes:
        ev.append({"date": o["Date"], "module": "Outcome", "event": o["Outcome"].replace("_", " ")})
    ev.sort(key=lambda e: e["date"], reverse=True)
    return ev[:60]
