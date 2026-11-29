"""M2 RMS & Margin Monitor: shortfalls, penalty estimates, square-off priority, urgent MTM,
stock-future expiry (physical settlement) warnings."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from opspilot.core import alerts, outcomes
from opspilot.core.clock import trading_days
from opspilot.core.models import (
    Alert,
    Client,
    FnoPosition,
    Holding,
    MarginSnapshot,
    MarketIndex,
    Outcome,
)
from opspilot.core.rules import rms as r
from opspilot.core.schemas import AlertIn
from opspilot.jobs.registry import ModuleJob, register

MODULE = "M2"
PAGE = "pages/11_RMS_Margin.py"


@dataclass
class DayMargin:
    client_id: str
    day: date
    peak_required: Decimal
    cash: Decimal
    collateral: Decimal

    @property
    def usable(self) -> Decimal:
        return r.usable_margin(self.cash, self.collateral)

    @property
    def shortfall(self) -> Decimal:
        return r.shortfall(self.peak_required, self.usable)


@dataclass
class ShortfallRow:
    client: Client
    m: DayMargin
    consecutive: int
    days_in_month: int
    exempt: bool
    pen: r.Penalty
    pen_next: r.Penalty  # if it continues tomorrow (= penalty avoided if resolved)
    priority: int
    mtm_today: Decimal
    mtm_last3: Decimal


def day_margins(session: Session, start: date, end: date) -> dict[str, dict[date, DayMargin]]:
    rows = session.execute(
        select(MarginSnapshot.client_id, MarginSnapshot.date, func.max(MarginSnapshot.required_margin),
               func.min(MarginSnapshot.cash_available),
               func.min(MarginSnapshot.collateral_value_post_haircut))
        .where(MarginSnapshot.date >= start, MarginSnapshot.date <= end)
        .group_by(MarginSnapshot.client_id, MarginSnapshot.date)).all()
    out: dict[str, dict[date, DayMargin]] = defaultdict(dict)
    for cid, d, req, cash, coll in rows:
        out[cid][d] = DayMargin(cid, d, Decimal(str(req)), Decimal(str(cash)), Decimal(str(coll)))
    return out


def mtm_by_day(session: Session, start: date, end: date) -> dict[str, dict[date, Decimal]]:
    out: dict[str, dict[date, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for cid, d, mtm in session.execute(
            select(FnoPosition.client_id, FnoPosition.as_of_date, func.sum(FnoPosition.mtm))
            .where(FnoPosition.as_of_date >= start, FnoPosition.as_of_date <= end)
            .group_by(FnoPosition.client_id, FnoPosition.as_of_date)):
        out[cid][d] = Decimal(str(mtm))
    return out


def shortfalls(session: Session, today: date, rm_id: str | None = None) -> list[ShortfallRow]:
    start = min(today.replace(day=1), today - timedelta(days=20))
    margins = day_margins(session, start, today)
    mtm = mtm_by_day(session, today - timedelta(days=10), today)
    tdays = trading_days(start, today)
    closes = [(d, Decimal(c)) for d, c in session.execute(
        select(MarketIndex.date, MarketIndex.close).where(MarketIndex.index_name == "NIFTY",
                                                          MarketIndex.date <= today))]
    big = r.big_move_days(closes)
    clients = {c.client_id: c for c in session.execute(select(Client)).scalars()}
    out = []
    for cid, by_day in margins.items():
        m = by_day.get(today)
        if m is None or m.shortfall <= 0:
            continue
        c = clients[cid]
        if rm_id and c.rm_id != rm_id:
            continue
        hist = [(d, by_day[d].shortfall > 0) if d in by_day else (d, False) for d in tdays]
        consec = r.consecutive_shortfall_days(hist)
        in_month = sum(1 for d, s in hist if s and d.month == today.month and d.year == today.year)
        start_day = [d for d, _ in hist][-consec] if consec else today
        exempt = r.big_move_exempt(today, start_day, tdays, big)
        pen = r.penalty(m.shortfall, m.peak_required, consec, in_month, exempt)
        pen_next = r.penalty(m.shortfall, m.peak_required, consec + 1, in_month + 1)
        last3 = sorted(mtm.get(cid, {}).items())[-3:]
        mtm3 = sum((v for _, v in last3), Decimal(0))
        out.append(ShortfallRow(c, m, consec, in_month, exempt, pen, pen_next,
                                r.squareoff_priority(pen.shortfall_pct, consec, mtm3, m.peak_required),
                                mtm.get(cid, {}).get(today, Decimal(0)), mtm3))
    return sorted(out, key=lambda x: -x.priority)


def positions_today(session: Session, today: date, rm_id: str | None = None):  # noqa: ANN201
    q = (select(FnoPosition, Client).join(Client, Client.client_id == FnoPosition.client_id)
         .where(FnoPosition.as_of_date == today))
    if rm_id:
        q = q.where(Client.rm_id == rm_id)
    return session.execute(q.order_by(FnoPosition.client_id)).all()


def expiry_warnings(session: Session, today: date, rm_id: str | None = None):  # noqa: ANN201
    out = []
    for p, c in positions_today(session, today, rm_id):
        if p.instrument_type != "stock_fut":
            continue
        stage = r.expiry_stage(today, p.expiry_date)
        if stage:
            out.append((p, c, stage))
    return out


def collateral_view(session: Session, rm_id: str | None = None):  # noqa: ANN201
    q = (select(Holding, Client).join(Client, Client.client_id == Holding.client_id)
         .where(Holding.pledged_qty > 0))
    if rm_id:
        q = q.where(Client.rm_id == rm_id)
    rows = []
    for h, c in session.execute(q):
        value = h.ltp * h.pledged_qty
        rows.append({"Client": c.name, "ID": c.client_id, "Symbol": h.symbol, "Pledged qty": h.pledged_qty,
                     "Market value": value, "Haircut %": float(h.haircut_pct),
                     "Collateral after haircut": (value * (1 - h.haircut_pct / 100)).quantize(Decimal("0.01"))})
    return rows


def check(session: Session, today: date) -> list[AlertIn]:
    out: list[AlertIn] = []
    for s in shortfalls(session, today):
        sev = "critical" if s.priority >= 60 else "high"
        out.append(AlertIn(
            module=MODULE, alert_type="margin_shortfall", severity=sev, entity_type="client",
            entity_id=s.client.client_id, client_id=s.client.client_id,
            title=f"Margin shortfall {s.m.shortfall} (priority {s.priority}) · {s.client.name}",
            facts={"client_name": s.client.name, "client_id": s.client.client_id,
                   "required": s.m.peak_required, "cash": s.m.cash, "collateral": s.m.collateral,
                   "usable": s.m.usable, "shortfall": s.m.shortfall,
                   "shortfall_pct": s.pen.shortfall_pct, "rate_pct": s.pen.rate_pct,
                   "penalty": s.pen.penalty, "gst": s.pen.gst, "penalty_total": s.pen.total,
                   "exempt": s.exempt, "consecutive_days": s.consecutive,
                   "days_in_month": s.days_in_month, "priority": s.priority,
                   "penalty_if_continues": s.pen_next.total, "date": today}))
        if r.mtm_loss_urgent(s.mtm_today, s.m.usable):
            out.append(_urgent(s.client, s.mtm_today, s.m.usable, today))
    # Urgent MTM for clients without a shortfall
    margins = day_margins(session, today, today)
    mtm = mtm_by_day(session, today, today)
    flagged = {a.entity_id for a in out if a.alert_type == "mtm_loss_urgent"}
    clients = None
    for cid, by_day in margins.items():
        m = by_day.get(today)
        loss = mtm.get(cid, {}).get(today, Decimal(0))
        if m and cid not in flagged and r.mtm_loss_urgent(loss, m.usable):
            clients = clients or {c.client_id: c for c in session.execute(select(Client)).scalars()}
            out.append(_urgent(clients[cid], loss, m.usable, today))
    for p, c, stage in expiry_warnings(session, today):
        qty = abs(p.lots) * p.lot_size
        out.append(AlertIn(
            module=MODULE, alert_type="stock_future_expiry", severity="high" if stage == "week" else "warning",
            entity_type="position", entity_id=f"{c.client_id}:{p.instrument}:{stage}",
            client_id=c.client_id, once=True,
            title=f"{p.instrument} expires {p.expiry_date:%d %b}: physical settlement "
                  f"({'expiry week' if stage == 'week' else 'expiry month'}) · {c.name}",
            facts={"client_name": c.name, "client_id": c.client_id, "instrument": p.instrument,
                   "lots": abs(p.lots), "direction": "long" if p.lots > 0 else "short",
                   "quantity": qty, "expiry_date": p.expiry_date,
                   "contract_value": (p.settlement_price * qty).quantize(Decimal("0.01")),
                   "stage": stage}))
    return out


def _urgent(c: Client, loss: Decimal, usable: Decimal, today: date) -> AlertIn:
    return AlertIn(
        module=MODULE, alert_type="mtm_loss_urgent", severity="critical", entity_type="client",
        entity_id=c.client_id, client_id=c.client_id,
        title=f"MTM loss {-loss} is {(-loss / usable * 100):.0f}% of usable margin · {c.name}",
        facts={"client_name": c.name, "client_id": c.client_id, "mtm_loss": -loss,
               "usable": usable, "loss_pct": (-loss / usable * 100).quantize(Decimal("0.01")),
               "date": today})


def track_outcomes(session: Session, today: date) -> int:
    """Shortfall resolved = the next trading day's margin shows no shortfall."""
    rows = session.execute(
        select(Alert).outerjoin(Outcome, Outcome.alert_id == Alert.alert_id)
        .where(Alert.module == MODULE, Alert.alert_type == "margin_shortfall",
               Alert.status.in_(("open", "actioned")), Outcome.outcome_id.is_(None),
               Alert.created_for_date < today)).scalars().all()
    n = 0
    for a in rows:
        nxt = [d for d in trading_days(a.created_for_date + timedelta(days=1), today)]
        if not nxt:
            continue
        m = day_margins(session, nxt[0], nxt[0]).get(a.client_id, {}).get(nxt[0])
        if m is None or m.shortfall <= 0:
            outcomes.record_outcome(session, a, "shortfall_resolved", today,
                                    Decimal(a.facts.get("penalty_if_continues", "0")))
            n += 1
        else:
            alerts.set_status(session, a, "dismissed")  # superseded by the next day's alert
    return n


def brief(session: Session, today: date) -> list[dict]:
    rows = shortfalls(session, today)
    total = sum((s.m.shortfall for s in rows), Decimal(0))
    pen = sum((s.pen.total for s in rows), Decimal(0))
    from opspilot.core.formatting import format_inr, format_inr_short  # noqa: PLC0415

    lines = [{"text": f"{len(rows)} clients short of margin · {format_inr_short(total)} · est. "
                      f"penalty {format_inr(pen)} incl. GST", "page": PAGE, "count": len(rows),
              "severity": "high" if rows else None}]
    ew = expiry_warnings(session, today)
    if ew:
        wk = sum(1 for *_, st in ew if st == "week")
        lines.append({"text": f"{len(ew)} stock-future positions expiring this month (physical "
                              f"settlement) · {wk} in expiry week", "page": PAGE, "count": len(ew)})
    return lines


register(ModuleJob(MODULE, check, brief))
outcomes.register_checker(MODULE, track_outcomes)
