"""M6 Client Support Copilot: triage tickets with support_graph, draft grounded replies from
client facts + KB, escalate complaints and suspicious tickets, track SLAs.

    python -m opspilot.modules.support --eval      # writes docs/eval_support.md
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from opspilot.core import asof, audit, clock, drafts, outcomes
from opspilot.core.ai import grounding
from opspilot.core.ai.graphs import support_graph
from opspilot.core.config import PROJECT_ROOT, rule
from opspilot.core.models import (
    Alert,
    Client,
    Complaint,
    Draft,
    Ipo,
    IpoApplication,
    KbDoc,
    LedgerEntry,
    MfScheme,
    OutboxMessage,
    Outcome,
    Payout,
    SipDebit,
    SipMandate,
    Ticket,
    Trade,
)
from opspilot.core.rules import support as r
from opspilot.core.schemas import AlertIn
from opspilot.jobs.registry import ModuleJob, register

MODULE = "M6"
PAGE = "pages/15_Support_Copilot.py"
REPLY_TYPES = ("ticket_reply", "ticket_complaint")


def kb_docs(session: Session) -> list[tuple[str, str, str, list[str]]]:
    return [(d.doc_id, d.title, d.body, list(d.tags)) for d in session.execute(select(KbDoc)).scalars()]


def client_facts(session: Session, client: Client, category: str, now: datetime) -> dict[str, Any]:
    """Only the facts needed for the reply. No PAN or phone number ever goes in here."""
    f: dict[str, Any] = {"client_name": client.name, "client_id": client.client_id}
    cid = client.client_id
    if category == "payout_status":
        p = session.execute(select(Payout).where(Payout.client_id == cid, Payout.requested_at <= now)
                            .order_by(Payout.requested_at.desc()).limit(1)).scalar_one_or_none()
        if p:
            st = asof.payout_status(p, now)
            f |= {"payout_amount": p.amount, "payout_requested_on": p.requested_at.date(),
                  "payout_status": st,
                  "payout_processed_on": p.processed_at.date() if st != "requested" else None,
                  "payout_utr": p.utr if st == "processed" else None}
    elif category == "fund_addition":
        e = session.execute(select(LedgerEntry).where(
            LedgerEntry.client_id == cid, LedgerEntry.type == "payin", LedgerEntry.date <= now.date())
            .order_by(LedgerEntry.date.desc()).limit(1)).scalar_one_or_none()
        if e:
            f |= {"last_payin_amount": e.amount, "last_payin_date": e.date}
    elif category == "contract_note":
        t = session.execute(select(Trade).where(Trade.client_id == cid, Trade.trade_date < now.date())
                            .order_by(Trade.trade_date.desc()).limit(1)).scalar_one_or_none()
        if t:
            f |= {"last_trade_date": t.trade_date,
                  "note_sent": bool(t.contract_note_sent_at and t.contract_note_sent_at <= now)}
    elif category == "ipo_status":
        row = session.execute(select(IpoApplication, Ipo).join(Ipo, Ipo.ipo_id == IpoApplication.ipo_id)
                              .where(IpoApplication.client_id == cid, IpoApplication.submitted_at <= now)
                              .order_by(IpoApplication.submitted_at.desc()).limit(1)).first()
        if row:
            a, ipo = row
            f |= {"ipo_company": ipo.company, "ipo_status": asof.application_status(a, ipo, now)}
    elif category == "sip_query":
        row = session.execute(select(SipDebit, SipMandate, MfScheme)
                              .join(SipMandate, SipMandate.sip_id == SipDebit.sip_id)
                              .join(MfScheme, MfScheme.scheme_code == SipMandate.scheme_code)
                              .where(SipMandate.client_id == cid, SipDebit.due_date <= now.date())
                              .order_by(SipDebit.due_date.desc()).limit(1)).first()
        if row:
            d, sip, sch = row
            f |= {"sip_scheme": sch.name.split(" - ")[0], "sip_amount": sip.amount,
                  "sip_last_debit_date": d.due_date, "sip_last_debit_status": d.status}
    return f


def _next_complaint_id(session: Session) -> str:
    n = session.execute(select(func.count()).select_from(Complaint)).scalar_one()
    return f"CP{n + 1:04d}"


def triage(session: Session, today: date) -> list[AlertIn]:
    """Run support_graph on every new ticket received up to now and update the ticket."""
    now = clock.combine_ist(today, clock.get_sim_time(session))
    kb = kb_docs(session)
    out: list[AlertIn] = []
    rows = session.execute(select(Ticket, Client).join(Client, Client.client_id == Ticket.client_id)
                           .where(Ticket.status == "new", Ticket.received_at <= now)
                           .order_by(Ticket.received_at)).all()
    for t, c in rows:
        state = support_graph.run(t.text, {"client_name": c.name, "client_id": c.client_id}, kb,
                                  session, facts_fn=lambda cat, c=c: client_facts(session, c, cat, now))
        cat = state["category"]
        before = {"status": t.status}
        t.predicted_category = cat
        t.injection_flag = bool(state.get("injection_flagged"))
        t.sla_due_at = r.sla_due(t.received_at, cat)
        base = {"ticket_id": t.ticket_id, "client_name": c.name, "client_id": c.client_id}
        if t.injection_flag:
            t.status = "escalated"
            t.assigned_to = "Compliance / senior support"
            out.append(AlertIn(module=MODULE, alert_type="ticket_suspicious", severity="critical",
                               entity_type="ticket", entity_id=t.ticket_id, client_id=c.client_id,
                               once=True, title=f"Suspicious ticket flagged · {c.name}",
                               facts=base | {"reasons": state["injection_reasons"]}))
        else:
            facts = state["facts"] | base | {"received_at": t.received_at, "sla_due": t.sla_due_at}
            if cat == "complaint":
                cid = _next_complaint_id(session)
                session.add(Complaint(complaint_id=cid, client_id=c.client_id, source="direct",
                                      received_at=t.received_at, due_at=t.sla_due_at, status="open",
                                      summary=t.text[:400]))
                session.flush()
                t.status, t.assigned_to = "escalated", "Grievance desk"
                facts |= {"complaint_id": cid, "complaint_due": t.sla_due_at.date()}
                atype, sev, title = "ticket_complaint", "high", f"Complaint {cid} escalated · {c.name}"
            else:
                t.status = "drafted"
                st = r.sla_status(now, t.received_at, t.sla_due_at)
                sev = {"ok": "info", "near_breach": "warning", "breached": "high"}[st]
                atype, title = "ticket_reply", f"Reply ready ({cat.replace('_', ' ')}) · {c.name}"
            out.append(AlertIn(module=MODULE, alert_type=atype, severity=sev, entity_type="ticket",
                               entity_id=t.ticket_id, client_id=c.client_id, once=True, title=title,
                               facts=facts))
        session.flush()
        audit.log(session, "ticket_triaged", None, "ticket", t.ticket_id, before=before,
                  after={"status": t.status, "category": cat, "injection_flag": t.injection_flag})
    return out


def check(session: Session, today: date) -> list[AlertIn]:
    out = triage(session, today)
    now = clock.combine_ist(today, clock.get_sim_time(session))
    for t, c in session.execute(select(Ticket, Client).join(Client, Client.client_id == Ticket.client_id)
                                .where(Ticket.status.in_(("drafted", "escalated")),
                                       Ticket.sla_due_at.is_not(None), Ticket.sla_due_at < now)).all():
        out.append(AlertIn(module=MODULE, alert_type="ticket_sla_breached", severity="high",
                           entity_type="ticket_sla", entity_id=t.ticket_id, client_id=c.client_id,
                           once=True, title=f"SLA breached on {t.ticket_id} · {c.name}",
                           facts={"ticket_id": t.ticket_id, "sla_due": t.sla_due_at}))
    soon = now + timedelta(days=3)
    for cp, c in session.execute(select(Complaint, Client).join(Client, Client.client_id == Complaint.client_id)
                                 .where(Complaint.source.in_(("scores", "odr")), Complaint.status == "open",
                                        Complaint.received_at <= now, Complaint.due_at <= soon)).all():
        out.append(AlertIn(module=MODULE, alert_type="scores_due", severity="high", entity_type="complaint",
                           entity_id=cp.complaint_id, client_id=c.client_id, once=True,
                           title=f"{cp.source.upper()} complaint {cp.complaint_id} due {cp.due_at:%d %b} · {c.name}",
                           facts={"complaint_id": cp.complaint_id, "due_at": cp.due_at}))
    return out


def _on_reply_sent(session: Session, alert: Alert, draft: Draft) -> None:
    t = session.execute(select(Ticket).where(Ticket.ticket_id == alert.entity_id)).scalar_one_or_none()
    if t is not None and t.status in ("drafted", "escalated"):
        before = t.status
        t.status = "replied" if alert.alert_type == "ticket_reply" else "escalated"
        audit.log(session, "ticket_replied", None, "ticket", t.ticket_id,
                  before={"status": before}, after={"status": t.status, "draft_id": draft.draft_id})


def track_outcomes(session: Session, today: date) -> int:
    """Within SLA if the approved reply reached the (simulated) outbox before the due time."""
    now = clock.combine_ist(today, clock.get_sim_time(session))
    n = 0
    rows = session.execute(select(Alert).outerjoin(Outcome, Outcome.alert_id == Alert.alert_id)
                           .where(Alert.module == MODULE, Alert.alert_type.in_(REPLY_TYPES),
                                  Outcome.outcome_id.is_(None))).scalars().all()
    for a in rows:
        t = session.execute(select(Ticket).where(Ticket.ticket_id == a.entity_id)).scalar_one()
        sent = session.execute(select(OutboxMessage.sent_at).join(Draft, Draft.draft_id == OutboxMessage.draft_id)
                               .where(Draft.alert_id == a.alert_id)).scalar_one_or_none()
        if sent is not None:
            kind = "ticket_within_sla" if sent <= t.sla_due_at else "ticket_breached"
        elif now > t.sla_due_at:
            kind = "ticket_breached"
        else:
            continue
        outcomes.record_outcome(session, a, kind, today)
        n += 1
    return n


def brief(session: Session, today: date) -> list[dict]:
    now = clock.combine_ist(today, clock.get_sim_time(session))
    new = session.execute(select(func.count()).select_from(Ticket).where(
        Ticket.received_at > now - timedelta(hours=24), Ticket.received_at <= now)).scalar_one()
    open_t = session.execute(select(Ticket).where(Ticket.status.in_(("drafted", "escalated")),
                                                  Ticket.sla_due_at.is_not(None))).scalars().all()
    st = Counter(r.sla_status(now, t.received_at, t.sla_due_at) for t in open_t)
    sus = session.execute(select(func.count()).select_from(Ticket).where(
        Ticket.injection_flag.is_(True), Ticket.received_at > now - timedelta(hours=24),
        Ticket.received_at <= now)).scalar_one()
    lines = [{"text": f"{new} new tickets (24h) · {st['near_breach']} near SLA · {st['breached']} "
                      f"breached · {sus} suspicious ticket{'s' if sus != 1 else ''} flagged",
              "page": PAGE, "count": new, "severity": "critical" if sus else None}]
    comp = session.execute(select(func.count()).select_from(Complaint).where(
        Complaint.status == "open", Complaint.received_at <= now)).scalar_one()
    if comp:
        lines.append({"text": f"{comp} open complaints (SCORES/ODR resolution window "
                              f"{rule('support.scores_resolution_days')} days)", "page": PAGE, "count": comp})
    return lines


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------

def evaluate(session: Session) -> dict[str, Any]:
    """Classifier accuracy and confusion matrix vs true_category; grounding pass rate of the
    template reply for every non-suspicious ticket (client facts as of when it arrived)."""
    kb = kb_docs(session)
    rows = session.execute(select(Ticket, Client).join(Client, Client.client_id == Ticket.client_id)
                           .order_by(Ticket.ticket_id)).all()
    conf: dict[str, Counter[str]] = defaultdict(Counter)
    correct, grounded, drafted, flagged = 0, 0, 0, []
    for t, c in rows:
        state = support_graph.run(t.text, {"client_name": c.name, "client_id": c.client_id}, kb,
                                  None, facts_fn=lambda cat, c=c, t=t: client_facts(
                                      session, c, cat, t.received_at))
        pred = state["category"]
        conf[t.true_category][pred] += 1
        correct += pred == t.true_category
        if state.get("injection_flagged"):
            flagged.append(t.ticket_id)
            continue
        drafted += 1
        grounded += grounding.check(state["draft"], state["facts"]).passed
    labels = list(r.LABELS)
    per = {}
    for lab in labels:
        tp = conf[lab][lab]
        fp = sum(conf[o][lab] for o in labels if o != lab)
        fn = sum(conf[lab][o] for o in labels if o != lab)
        per[lab] = {"precision": tp / (tp + fp) if tp + fp else 0.0,
                    "recall": tp / (tp + fn) if tp + fn else 0.0, "support": sum(conf[lab].values())}
    return {"n": len(rows), "accuracy": correct / len(rows) if rows else 0.0, "labels": labels,
            "confusion": {k: dict(v) for k, v in conf.items()}, "per_label": per,
            "grounding_pass_rate": grounded / drafted if drafted else 0.0, "drafted": drafted,
            "flagged": flagged}


def write_report(res: dict[str, Any], path: Path) -> None:
    labs = res["labels"]
    short = {lab: lab.replace("_status", "").replace("_query", "").replace("_", " ")[:10] for lab in labs}
    lines = ["# Support Copilot evaluation", "",
             "Synthetic tickets (seed 42), template mode (keyword classifier, no LLM).", "",
             "> Caveat: the synthetic tickets are generated from a small set of phrasings and the "
             "keyword rules were written for the same label set, so this accuracy is optimistic. "
             "Real tickets are messier; LLM mode (`support_graph` with a fixed label set) and a "
             "labelled sample of real tickets would be needed for a meaningful estimate.", "",
             f"- Tickets evaluated: **{res['n']}**",
             f"- Classification accuracy: **{res['accuracy']:.1%}**",
             f"- Suspicious tickets flagged (no draft): **{len(res['flagged'])}** "
             f"({', '.join(res['flagged'])})",
             f"- Grounding pass rate of drafted replies: **{res['grounding_pass_rate']:.1%}** "
             f"({res['drafted']} replies)", "",
             "## Per label", "", "| Label | Precision | Recall | Support |", "| --- | --- | --- | --- |"]
    for lab in labs:
        p = res["per_label"][lab]
        lines.append(f"| {lab} | {p['precision']:.2f} | {p['recall']:.2f} | {p['support']} |")
    lines += ["", "## Confusion matrix (rows = true, columns = predicted)", "",
              "| true \\ predicted | " + " | ".join(short[x] for x in labs) + " |",
              "| --- |" + " --- |" * len(labs)]
    for t in labs:
        row = res["confusion"].get(t, {})
        lines.append(f"| {t} | " + " | ".join(str(row.get(p, 0)) for p in labs) + " |")
    lines += ["", "Regenerate with `python -m opspilot.modules.support --eval`.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


drafts.register_on_sent("ticket_reply", _on_reply_sent)
drafts.register_on_sent("ticket_complaint", _on_reply_sent)
register(ModuleJob(MODULE, check, brief))
outcomes.register_checker(MODULE, track_outcomes)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval", action="store_true")
    a = ap.parse_args()
    if a.eval:
        from opspilot.core.db import session_scope  # noqa: PLC0415

        with session_scope() as s:
            res = evaluate(s)
        out = PROJECT_ROOT / "docs" / "eval_support.md"
        write_report(res, out)
        print(f"accuracy {res['accuracy']:.1%}, grounding {res['grounding_pass_rate']:.1%} -> {out}")


if __name__ == "__main__":
    main()
