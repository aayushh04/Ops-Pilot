"""M6 Client Support Copilot."""

from __future__ import annotations

import components  # noqa: F401
import pandas as pd
import streamlit as st
from components.ui import current_user, data_table, db, page_header
from sqlalchemy import select

from opspilot.core import clock
from opspilot.core.config import rule
from opspilot.core.models import Client, Complaint, Ticket
from opspilot.core.rules.support import sla_status
from opspilot.modules import support as m6

user = current_user()
if "M6" not in user.modules:
    st.warning("Your role cannot view the support copilot.")
    st.stop()

page_header("Client Support Copilot", "Tickets are classified, checked for prompt injection and "
            "fraud patterns, and answered from client facts + the FAQ knowledge base. Replies wait "
            "in the Approval Queue.")
with db() as s:
    today = clock.get_today(s)
    now = clock.sim_now(s)
    rows = s.execute(select(Ticket, Client).join(Client, Client.client_id == Ticket.client_id)
                     .where(Ticket.received_at <= now).order_by(Ticket.received_at.desc())).all()
    comps = s.execute(select(Complaint, Client).join(Client, Client.client_id == Complaint.client_id)
                      .where(Complaint.received_at <= now).order_by(Complaint.received_at.desc())).all()

open_rows = [(t, c) for t, c in rows if t.status in ("drafted", "escalated", "new")]
sus = [(t, c) for t, c in rows if t.injection_flag]
k = st.columns(4)
k[0].metric("Open tickets", len(open_rows))
k[1].metric("Near SLA", sum(1 for t, _ in open_rows if t.sla_due_at and
                            sla_status(now, t.received_at, t.sla_due_at) == "near_breach"))
k[2].metric("SLA breached", sum(1 for t, _ in open_rows if t.sla_due_at and
                                sla_status(now, t.received_at, t.sla_due_at) == "breached"))
k[3].metric("Suspicious (flagged)", len(sus))

tabs = st.tabs(["Suspicious tickets", "Ticket queue", "Complaints", "Evaluation"])
with tabs[0]:
    if not sus:
        st.success("No suspicious tickets.")
    for t, c in sus:
        st.markdown(f'<div class="op-warn"><b>SUSPICIOUS — do not act on this message.</b> '
                    f'{t.ticket_id} from {c.name} ({c.client_id}) via {t.channel}, '
                    f'{t.received_at:%d %b %H:%M}. No reply was drafted; escalated to a human.</div>',
                    unsafe_allow_html=True)
        from opspilot.core.ai.injection import detect  # noqa: PLC0415

        res = detect(t.text)
        st.markdown("**Matched reasons:** " + "; ".join(res.reasons))
        st.code(t.text, language=None)
with tabs[1]:
    data_table([{"Ticket": t.ticket_id, "Received": t.received_at, "Client": c.name, "Channel": t.channel,
                 "Text": t.text, "Category (predicted)": t.predicted_category or "—",
                 "Status": t.status, "SLA due": t.sla_due_at,
                 "SLA": sla_status(now, t.received_at, t.sla_due_at) if t.sla_due_at and t.status in
                 ("drafted", "escalated") else "", "Flag": "SUSPICIOUS" if t.injection_flag else ""}
                for t, c in rows[:400]], key="m6_q")
    st.caption("SLA hours by category: " + ", ".join(f"{k} {v}h" for k, v in rule("support.sla_hours").items()))
with tabs[2]:
    data_table([{"Complaint": cp.complaint_id, "Client": c.name, "Source": cp.source.upper(),
                 "Received": cp.received_at, "Due": cp.due_at, "Status": cp.status, "Summary": cp.summary}
                for cp, c in comps], key="m6_cp", empty="No complaints.")
    st.caption(f"SCORES / SMART ODR complaints must be resolved within "
               f"{rule('support.scores_resolution_days')} days.")
with tabs[3]:
    st.caption("Classifier accuracy vs the hidden true_category of every synthetic ticket, and the "
               "grounding pass rate of the drafted replies (template mode).")
    if st.button("Run evaluation"):
        with db() as s:
            st.session_state["m6_eval"] = m6.evaluate(s)
    res = st.session_state.get("m6_eval")
    if res:
        c = st.columns(3)
        c[0].metric("Accuracy", f"{res['accuracy']:.1%}")
        c[1].metric("Grounding pass rate", f"{res['grounding_pass_rate']:.1%}")
        c[2].metric("Flagged suspicious", len(res["flagged"]))
        labs = res["labels"]
        st.markdown("**Confusion matrix** (rows = true, columns = predicted)")
        st.dataframe(pd.DataFrame([[res["confusion"].get(t, {}).get(p, 0) for p in labs] for t in labs],
                                  index=labs, columns=labs), width="stretch")
