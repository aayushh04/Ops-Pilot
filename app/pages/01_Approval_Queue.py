"""Approval Queue: every client-facing message waits here for a human decision.

The selected draft owns the review pane: printed as an instrument with its facts on a MICR band;
once approved it is shown crossed, like an A/C PAYEE cheque.
"""

from __future__ import annotations

import components  # noqa: F401
import streamlit as st
from components.ui import (
    amount_boxes,
    badge,
    current_user,
    data_table,
    db,
    esc,
    facts_table,
    instrument,
    page_header,
)
from sqlalchemy import select

from opspilot.core import drafts as dr
from opspilot.core.formatting import format_datetime
from opspilot.core.models import Alert, Client, Draft
from opspilot.core.roles import MODULES

SEV_RANK = {"critical": 0, "high": 1, "warning": 2, "info": 3}

user = current_user()
page_header("Approval Queue", "Nothing reaches a client until someone with the right role approves it. "
            "Approved messages go to a simulated outbox, never a real phone or inbox.")

with db() as s:
    q = (select(Draft, Alert, Client).outerjoin(Alert, Alert.alert_id == Draft.alert_id)
         .outerjoin(Client, Client.client_id == Draft.client_id)
         .where(Draft.module.in_(user.modules)))
    if user.own_clients_only:
        q = q.where(Client.rm_id == user.user_id)
    rows = s.execute(q.order_by(Draft.draft_id.desc())).all()

if not rows:
    st.markdown('<div class="op-note">No drafts yet. The daily job writes a draft for every alert that '
                'has a message template; run it from the Daily Ops Brief.</div>', unsafe_allow_html=True)
    st.stop()

pending = [(d, a, c) for d, a, c in rows if d.status == "draft"]
done = [(d, a, c) for d, a, c in rows if d.status != "draft"]
urgent = sum(1 for _, a, _ in pending if a and a.severity in ("critical", "high"))
ungrounded = sum(1 for d, _, _ in pending if not d.grounding_passed)
amount_boxes([
    ("Awaiting approval", f"{len(pending):,}", "Drafts in your desks"),
    ("Critical or high", f"{urgent:,}", "Review these first"),
    ("Grounding failures", f"{ungrounded:,}", "Numbers not found in the facts"),
    ("Decided", f"{len(done):,}", "Approved, sent or rejected"),
])

tab_pending, tab_done = st.tabs([f"Pending · {len(pending)}", f"Decided · {len(done)}"])

with tab_pending:
    f1, f2, f3, f4 = st.columns([1.2, 1, 1, 1.2])
    mods = sorted({d.module for d, _, _ in pending}, key=lambda m: (len(m), m))
    sel_mod = f1.multiselect("Desk", mods, format_func=lambda m: MODULES.get(m, m), placeholder="All desks")
    sel_sev = f2.multiselect("Severity", ["critical", "high", "warning", "info"],
                             format_func=str.title, placeholder="All severities")
    sel_ch = f3.multiselect("Channel", sorted({d.channel for d, _, _ in pending}), format_func=str.title,
                            placeholder="All channels")
    client_q = f4.text_input("Client", placeholder="Name or client ID", icon=":material/search:")
    filtered = [
        (d, a, c) for d, a, c in pending
        if (not sel_mod or d.module in sel_mod)
        and (not sel_sev or (a and a.severity in sel_sev))
        and (not sel_ch or d.channel in sel_ch)
        and (not client_q or (c and (client_q.lower() in c.name.lower()
                                     or client_q.upper() in c.client_id)))
    ]
    filtered.sort(key=lambda r: (SEV_RANK.get(r[1].severity if r[1] else "info", 3), -r[0].draft_id))
    if not filtered:
        st.markdown('<div class="op-note">Nothing pending for these filters. Clear a filter to see the '
                    'rest of the queue.</div>', unsafe_allow_html=True)
    else:
        options = {d.draft_id: (d, a, c) for d, a, c in filtered}
        pick = st.selectbox("Review draft", list(options), format_func=lambda i: (
            f"{(options[i][1].severity if options[i][1] else 'info').upper():<8} · "
            f"{options[i][2].name if options[i][2] else 'Internal'} · "
            f"{options[i][1].title.split(' · ')[0] if options[i][1] else ''}"))
        d, a, c = options[pick]

        with st.container(border=True):
            st.markdown(f'<div class="op-review-title">{badge(a.severity) if a else ""}'
                        f'<h3>{esc(a.title.split(" · ")[0] if a else "Draft")}</h3></div>', unsafe_allow_html=True)
            left, right = st.columns([7, 5], gap="large", vertical_alignment="top")
            with left:
                payee = c.name if c else "Internal"
                meta = f"{d.channel} · {MODULES.get(d.module, d.module)} · draft {d.draft_id}"
                st.markdown(instrument(d.body, payee, meta, d.facts), unsafe_allow_html=True)
                if d.grounding_passed:
                    st.markdown(f'<div style="margin-top:.6rem">{badge("info")} '
                                '<span style="font-size:.86rem;color:var(--muted)">Grounding passed: every '
                                'number, date and code above is in the facts.</span></div>',
                                unsafe_allow_html=True)
                else:
                    st.markdown('<div class="op-warn" style="margin-top:.6rem"><b>Grounding check failed.</b> '
                                + esc("; ".join(f"'{i['text']}': {i['reason']}" for i in d.grounding_issues))
                                + "</div>", unsafe_allow_html=True)
                with st.expander("Edit the message", icon=":material/edit:"):
                    new_body = st.text_area("Message", d.body, height=150, key=f"body_{pick}",
                                            label_visibility="collapsed")
                st.caption(f"Written by {d.generator}{' · edited' if d.edited else ''} · "
                           f"audience {d.audience} · created {format_datetime(d.created_at)}")
            with right:
                st.markdown('<div class="op-facts-head">Facts behind this message</div>',
                            unsafe_allow_html=True)
                st.markdown(facts_table(d.facts), unsafe_allow_html=True)

            with db() as s:
                live = s.get(Draft, pick)
                allowed = dr.user_can_approve(s, user, live)
            if not allowed:
                st.markdown(f'<div class="op-note">{esc(user.role_label)} cannot approve '
                            f'{esc(MODULES.get(d.module, d.module))} drafts for this client.</div>',
                            unsafe_allow_html=True)
            b1, b2, b3, _ = st.columns([1.35, 1, 1, 1.6])
            if b1.button("Approve and send", type="primary", disabled=not allowed, key=f"ap_{pick}",
                         icon=":material/check:", width="stretch"):
                with db() as s:
                    live = s.get(Draft, pick)
                    if new_body.strip() != live.body.strip():
                        res = dr.edit_draft(s, live, new_body, user)
                        if res.warning:
                            st.warning(res.warning)
                    dr.approve_draft(s, live, user)
                st.toast(f"Draft {pick} approved and placed in the simulated outbox.")
                st.rerun()
            if b2.button("Save edit", disabled=not allowed, key=f"ed_{pick}", icon=":material/save:",
                         width="stretch"):
                with db() as s:
                    res = dr.edit_draft(s, s.get(Draft, pick), new_body, user)
                if res.warning:
                    st.warning(res.warning + " Saved anyway; review it before approving.")
                else:
                    st.success("Edit saved. Grounding check passed.")
            with b3.popover("Reject", disabled=not allowed, icon=":material/close:", width="stretch"):
                reason = st.text_input("Reason (required)", key=f"rr_{pick}")
                if st.button("Reject draft", key=f"rj_{pick}", disabled=not reason.strip()):
                    with db() as s:
                        dr.reject_draft(s, s.get(Draft, pick), user, reason)
                    st.rerun()

        with db() as s:
            bulk = [d for d, _, _ in filtered if dr.bulk_approvable(s, s.get(Draft, d.draft_id))]
        bl, br = st.columns([4, 1.3], vertical_alignment="center")
        bl.markdown(f'<div style="font-size:.9rem"><b>Bulk approve</b> · {len(bulk)} low-risk drafts eligible '
                    '<span style="color:var(--muted)">(severity info, grounding passed)</span></div>',
                    unsafe_allow_html=True)
        if br.button("Approve all eligible", disabled=not bulk, width="stretch", icon=":material/done_all:"):
            with db() as s:
                ok, skipped = dr.bulk_approve(s, [s.get(Draft, d.draft_id) for d in bulk], user)
            st.toast(f"Approved {ok}; skipped {len(skipped)}.")
            st.rerun()

        st.markdown('<div class="op-desk-title" style="margin-top:1.2rem"><h3>Queue</h3></div>',
                    unsafe_allow_html=True)
        data_table([{"Draft": d.draft_id, "Severity": (a.severity if a else "info").title(),
                     "Desk": MODULES.get(d.module, d.module), "Client": c.name if c else "Internal",
                     "Channel": d.channel, "Grounded": "yes" if d.grounding_passed else "NO",
                     "Title": a.title if a else ""} for d, a, c in filtered], key="aq_pending", height=320)

with tab_done:
    sent = [(d, a, c) for d, a, c in done if d.status == "sent_simulated"][:4]
    if sent:
        cards = "".join(instrument(d.body, c.name if c else "Internal", f"{d.channel} · draft {d.draft_id}",
                                   d.facts, crossed_by=d.approved_by or "approved") for d, _a, c in sent)
        st.markdown(f'<div class="op-section-head">Recently approved</div><div class="op-instruments">{cards}</div>',
                    unsafe_allow_html=True)
    data_table([{"Draft": d.draft_id, "Desk": MODULES.get(d.module, d.module),
                 "Client": c.name if c else "Internal", "Status": d.status.replace("_", " "),
                 "By": d.approved_by or "", "Reason": d.rejected_reason or "", "Message": d.body}
                for d, a, c in done], key="aq_done", empty="No decisions yet. Approved and rejected "
               "drafts appear here.")
