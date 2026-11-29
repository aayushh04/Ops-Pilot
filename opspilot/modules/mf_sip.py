"""M3 MF & SIP Desk: daily checks, outcome tracking, brief lines and page data.

Pure rules live in core/rules/mf_sip.py and core/rules/tax.py; this module reads the
database as of a date, applies those rules and turns the results into alerts.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from opspilot.core import alerts, asof, outcomes
from opspilot.core.config import rule
from opspilot.core.models import Alert, Client, MfScheme, Outcome, SipDebit, SipMandate, User
from opspilot.core.portfolio import elss_unlocks, harvest_notes_due
from opspilot.core.rules import mf_sip as r
from opspilot.core.rules import tax
from opspilot.core.schemas import AlertIn
from opspilot.jobs.registry import ModuleJob, register

MODULE = "M3"
PAGE = "pages/12_MF_SIP_Desk.py"
BOUNCE_TYPES = ("sip_bounce_warning", "sip_bounce_high", "sip_first_debit_failed")


def short_scheme(name: str) -> str:
    """'Saffron Flexi Cap Fund - Regular Plan - Growth' -> 'Saffron Flexi Cap Fund'."""
    return name.split(" - ")[0]


@dataclass
class SipState:
    sip: SipMandate
    client: Client
    scheme: MfScheme
    rm_name: str
    debits: list[SipDebit]

    def as_rule_debits(self) -> list[r.Debit]:
        return [r.Debit(d.due_date, d.status, d.failure_reason) for d in self.debits]


def load_sip_states(session: Session, today: date, rm_id: str | None = None) -> list[SipState]:
    q = (select(SipMandate, Client, MfScheme, User.name)
         .join(Client, Client.client_id == SipMandate.client_id)
         .join(MfScheme, MfScheme.scheme_code == SipMandate.scheme_code)
         .join(User, User.user_id == Client.rm_id)
         .where(SipMandate.start_date <= today))
    if rm_id:
        q = q.where(Client.rm_id == rm_id)
    rows = session.execute(q.order_by(SipMandate.sip_id)).all()
    ids = [s.sip_id for s, *_ in rows]
    debits: dict[str, list[SipDebit]] = defaultdict(list)
    for d in session.execute(select(SipDebit).where(SipDebit.due_date <= today,
                                                    SipDebit.sip_id.in_(ids))
                             .order_by(SipDebit.due_date)).scalars():
        debits[d.sip_id].append(d)
    return [SipState(s, c, sch, rm, debits.get(s.sip_id, [])) for s, c, sch, rm in rows]


@dataclass
class Bounce:
    state: SipState
    debit: SipDebit
    assessment: r.BounceAssessment


def recent_bounces(states: list[SipState], today: date) -> list[Bounce]:
    """SIPs whose latest debit (due in the lookback window) failed."""
    lookback = int(rule("sip.bounce_lookback_days"))
    out = []
    for st in states:
        if not st.debits:
            continue
        last = st.debits[-1]
        if last.status != "failed" or not (today - timedelta(days=lookback) < last.due_date <= today):
            continue
        a = r.assess_bounce(st.as_rule_debits(), is_first_debit=len(st.debits) == 1)
        if a:
            out.append(Bounce(st, last, a))
    return out


def ending_soon(states: list[SipState], today: date) -> list[SipState]:
    return [s for s in states if asof.sip_status(s.sip, today) == "active"
            and r.ending_soon(s.sip.end_date, today)]


def _bounce_alert(b: Bounce) -> AlertIn:
    st, d, a = b.state, b.debit, b.assessment
    titles = {
        "sip_bounce_warning": "SIP debit failed",
        "sip_bounce_high": f"{a.consecutive} SIP debits failed in a row: one more cancels the SIP",
        "sip_first_debit_failed": "First debit of a new SIP failed (mandate not set up?)",
        "sip_cancelled": f"SIP cancelled after {a.consecutive} failed debits: RM to call about restarting",
    }
    return AlertIn(
        module=MODULE, alert_type=a.alert_type, severity=a.severity, entity_type="sip_debit",
        entity_id=f"{st.sip.sip_id}:{d.due_date.isoformat()}", client_id=st.client.client_id,
        title=f"{titles[a.alert_type]} · {st.client.name}", once=True,
        facts={
            "client_name": st.client.name, "client_id": st.client.client_id,
            "sip_id": st.sip.sip_id, "scheme": short_scheme(st.scheme.name),
            "amount": st.sip.amount, "failed_on": d.due_date,
            "failure_reason": d.failure_reason, "consecutive_failures": a.consecutive,
            "remaining_before_cancel": a.remaining_before_cancel,
            "cancel_threshold": int(rule("sip.consecutive_failures_to_cancel")),
            "next_due": r.next_due_date(d.due_date, st.sip.sip_day), "rm_name": st.rm_name,
        },
    )


def check(session: Session, today: date) -> list[AlertIn]:
    states = load_sip_states(session, today)
    out = [_bounce_alert(b) for b in recent_bounces(states, today)]
    for st in ending_soon(states, today):
        out.append(AlertIn(
            module=MODULE, alert_type="sip_ending_soon", severity="info", entity_type="sip",
            entity_id=f"{st.sip.sip_id}:{st.sip.end_date.isoformat()}",
            client_id=st.client.client_id, once=True,
            title=f"SIP ends on {st.sip.end_date:%d %b %Y} · {st.client.name}",
            facts={"client_name": st.client.name, "client_id": st.client.client_id,
                   "sip_id": st.sip.sip_id, "scheme": short_scheme(st.scheme.name),
                   "amount": st.sip.amount, "end_date": st.sip.end_date},
        ))
    clients = {c.client_id: c for c in session.execute(select(Client)).scalars()}
    rms = {u.user_id: u.name for u in session.execute(select(User)).scalars()}
    fy = tax.tax_year_label(today)
    for h in harvest_notes_due(session, today):
        c = clients[h.client_id]
        n = h.note
        out.append(AlertIn(
            module=MODULE, alert_type="tax_harvest_note", severity="info", entity_type="client",
            entity_id=f"{c.client_id}:{fy}", client_id=c.client_id, once=True,
            title=f"Tax-harvesting headroom {n.harvestable} · {c.name} (internal note for RM)",
            facts={"client_name": c.name, "client_id": c.client_id, "rm_name": rms[c.rm_id],
                   "tax_year": fy, "tax_year_end": tax.tax_year_end(today),
                   "realised_ltcg": n.realised_ltcg, "exemption": n.exemption,
                   "headroom": n.headroom, "unrealised_lt_gain": n.unrealised_lt_gain,
                   "harvestable": n.harvestable},
        ))
    return out


def track_outcomes(session: Session, today: date) -> int:
    """After a bounce alert: did the next debit succeed (SIP saved) or did the SIP cancel?"""
    rows = session.execute(
        select(Alert).outerjoin(Outcome, Outcome.alert_id == Alert.alert_id)
        .where(Alert.module == MODULE, Alert.alert_type.in_(BOUNCE_TYPES),
               Alert.status.in_(("open", "actioned")), Outcome.outcome_id.is_(None),
               Alert.created_for_date < today)
    ).scalars().all()
    cancel_at = int(rule("sip.consecutive_failures_to_cancel"))
    n = 0
    for a in rows:
        sip_id, due_s = a.entity_id.split(":")
        due = date.fromisoformat(due_s)
        nxt = session.execute(
            select(SipDebit).where(SipDebit.sip_id == sip_id, SipDebit.due_date > due,
                                   SipDebit.due_date <= today).order_by(SipDebit.due_date).limit(1)
        ).scalar_one_or_none()
        if nxt is None:
            continue
        high = a.alert_type in ("sip_bounce_high", "sip_first_debit_failed")
        if nxt.status == "success":
            if high:  # the spec's "SIP saved": the next debit after a high-priority alert worked
                outcomes.record_outcome(session, a, "sip_saved", today, Decimal(nxt.amount))
                n += 1
            else:
                alerts.set_status(session, a, "resolved")
        elif int(a.facts.get("consecutive_failures", 0)) + 1 >= cancel_at:
            outcomes.record_outcome(session, a, "sip_cancelled", today, Decimal(nxt.amount))
            n += 1
        else:
            alerts.set_status(session, a, "dismissed")  # superseded by the newer bounce alert
    return n


def brief(session: Session, today: date) -> list[dict]:
    states = load_sip_states(session, today)
    bounces = recent_bounces(states, today)
    by = defaultdict(int)
    for b in bounces:
        by[b.assessment.alert_type] += 1
    n_tax = len(harvest_notes_due(session, today))
    n_end = len(ending_soon(states, today))
    n_elss = len(elss_unlocks(session, today))
    lookback = int(rule("sip.bounce_lookback_days"))
    parts = [f"{len(bounces)} SIP bounces (last {lookback} days)",
             f"{by['sip_bounce_high']} one bounce from cancellation"]
    if by["sip_cancelled"]:
        parts.append(f"{by['sip_cancelled']} cancelled")
    if by["sip_first_debit_failed"]:
        parts.append(f"{by['sip_first_debit_failed']} new-SIP first debits failed")
    parts.append(f"{n_tax} tax-harvesting notes")
    return [
        {"text": " · ".join(parts), "page": PAGE, "count": len(bounces)},
        {"text": f"{n_end} SIPs ending in the next {rule('sip.ending_soon_days')} days · "
                 f"{n_elss} ELSS instalments unlock in the next 30 days", "page": PAGE,
         "count": n_end},
    ]


register(ModuleJob(MODULE, check, brief))
outcomes.register_checker(MODULE, track_outcomes)
