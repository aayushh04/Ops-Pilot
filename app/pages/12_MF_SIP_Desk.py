"""M3 MF & SIP Desk: bounce tracker, SIPs ending, tax-harvesting notes, ELSS unlocks,
portfolio review PDF."""

from __future__ import annotations

import components  # noqa: F401
import pandas as pd
import plotly.express as px
import streamlit as st
from components.ui import badge, current_user, data_table, db, debit_dots, page_header
from sqlalchemy import select

from opspilot.core import asof, clock
from opspilot.core.config import rule
from opspilot.core.formatting import format_inr
from opspilot.core.models import Client
from opspilot.core.portfolio import build_portfolio, elss_unlocks, tax_harvest_all
from opspilot.core.reports.portfolio_review import build_pdf
from opspilot.core.rules.mf_sip import REASON_TEXT
from opspilot.modules import mf_sip as m3

user = current_user()
if "M3" not in user.modules:
    st.warning("Your role cannot view the MF & SIP Desk.")
    st.stop()
rm = user.user_id if user.own_clients_only else None

page_header("MF & SIP Desk", "SIP bounces, renewals, tax-harvesting notes for RMs, ELSS unlocks "
            "and portfolio reviews." + (" Your clients only." if rm else ""))
st.link_button("Open the Mutual Fund Analyser", "https://mf-analyser-research.streamlit.app/", icon=":material/open_in_new:")

with db() as s:
    today = clock.get_today(s)
    states = m3.load_sip_states(s, today, rm)
    bounces = m3.recent_bounces(states, today)
    ending = m3.ending_soon(states, today)
    cq = select(Client.client_id, Client.name)
    if rm:
        cq = cq.where(Client.rm_id == rm)
    names = dict(s.execute(cq).all())
    client_ids = list(names)
    harvest = tax_harvest_all(s, today, client_ids)
    unlocks = elss_unlocks(s, today, client_ids=client_ids)

min_note = rule("tax.harvest_note_min_amount")
notes_due = [h for h in harvest if h.note.realised_ltcg > 0 and h.note.harvestable >= min_note]
k = st.columns(5)
k[0].metric(f"Bounces (last {rule('sip.bounce_lookback_days')} days)", len(bounces))
k[1].metric("One bounce from cancellation",
            sum(1 for b in bounces if b.assessment.alert_type == "sip_bounce_high"))
k[2].metric("Cancelled", sum(1 for b in bounces if b.assessment.alert_type == "sip_cancelled"))
k[3].metric(f"Ending in {rule('sip.ending_soon_days')} days", len(ending))
k[4].metric("Tax-harvesting notes", len(notes_due))

tabs = st.tabs(["Bounce tracker", "SIPs ending soon", "Tax-harvesting notes (internal)",
                "ELSS unlocks", "Portfolio review"])

with tabs[0]:
    st.caption(f"Rule: {rule('sip.high_priority_at_consecutive_failures')} failures in a row = high "
               f"priority; {rule('sip.consecutive_failures_to_cancel')} = cancelled by the AMC. "
               "Dots show the last 12 debits (green success, red failed).")
    if not bounces:
        st.success("No failed SIP debits in the lookback window.")
    order = {"sip_cancelled": 0, "sip_bounce_high": 1, "sip_first_debit_failed": 2,
             "sip_bounce_warning": 3}
    for b in sorted(bounces, key=lambda b: (order[b.assessment.alert_type], b.state.client.name)):
        stt, a = b.state, b.assessment
        label = {"sip_cancelled": "Cancelled — RM to call", "sip_bounce_high": "One more failure cancels",
                 "sip_first_debit_failed": "New SIP: first debit failed",
                 "sip_bounce_warning": "First failure"}[a.alert_type]
        sev = "critical" if a.alert_type == "sip_cancelled" else a.severity
        debits = [(d.due_date, d.status, d.failure_reason) for d in stt.debits[-12:]]
        st.markdown(
            f"{badge(sev)} **{stt.client.name}** ({stt.client.client_id}) · {m3.short_scheme(stt.scheme.name)} "
            f"· {format_inr(stt.sip.amount)} on day {stt.sip.sip_day} · {label} · failed "
            f"{b.debit.due_date:%d %b} {REASON_TEXT.get(b.debit.failure_reason or '', '')}<br>"
            f"{debit_dots(debits)}", unsafe_allow_html=True)
    st.markdown("**All SIPs with failures in their recent history**")
    rows = []
    for stt in states:
        last6 = stt.debits[-6:]
        fails = sum(1 for d in last6 if d.status == "failed")
        if fails:
            rows.append({"SIP": stt.sip.sip_id, "Client": stt.client.name, "Scheme": m3.short_scheme(
                stt.scheme.name), "Amount": stt.sip.amount, "Failures (last 6)": fails,
                "Status": asof.sip_status(stt.sip, today), "RM": stt.rm_name})
    data_table(rows, key="m3_fail", money_cols=("Amount",))

with tabs[1]:
    data_table([{"SIP": x.sip.sip_id, "Client": x.client.name, "Scheme": m3.short_scheme(x.scheme.name),
                 "Amount": x.sip.amount, "Ends": x.sip.end_date, "Days left": (x.sip.end_date - today).days,
                 "RM": x.rm_name} for x in sorted(ending, key=lambda e: e.sip.end_date)],
               key="m3_end", money_cols=("Amount",), empty="No SIPs ending soon.")

with tabs[2]:
    st.markdown('<div class="op-warn">Internal note for relationship managers only. Never sent to '
                'clients automatically. Indicative, not tax advice.</div>', unsafe_allow_html=True)
    st.caption(f"Headroom = max(0, ₹{rule('tax.equity_ltcg_exemption'):,} exemption − LTCG already "
               "booked this tax year). Harvestable = min(headroom, unrealised long-term equity fund "
               f"gains). A note is raised when LTCG has been booked and harvestable ≥ ₹{min_note:,}.")
    data_table([{"Client": names.get(h.client_id, h.client_id), "ID": h.client_id,
                 "Realised LTCG (this year)": h.note.realised_ltcg, "Headroom": h.note.headroom,
                 "Unrealised LT gains": h.note.unrealised_lt_gain, "Harvestable": h.note.harvestable,
                 "Note raised": "yes" if h in notes_due else ""}
                for h in sorted(harvest, key=lambda h: (h not in notes_due, -h.note.harvestable))],
               key="m3_tax", money_cols=("Realised LTCG (this year)", "Headroom", "Unrealised LT gains",
                                         "Harvestable"))

with tabs[3]:
    st.caption(f"Each ELSS instalment is locked for {rule('tax.elss_lock_in_years')} years from its own date.")
    data_table([{"Client": names.get(u.client_id, u.client_id), "Scheme": u.scheme_name,
                 "Instalment date": u.instalment_date, "Unlocks on": u.unlock_date,
                 "Units": float(u.units), "Value today": u.value} for u in unlocks],
               key="m3_elss", money_cols=("Value today",), empty="No ELSS units unlock in the next 30 days.")

with tabs[4]:
    with db() as s:
        oq = select(Client.client_id, Client.name).where(Client.seg_mf)
        if rm:
            oq = oq.where(Client.rm_id == rm)
        options = dict(s.execute(oq.order_by(Client.client_id)).all())
    cid = st.selectbox("Client", list(options), format_func=lambda c: f"{c} · {options[c]}",
                       index=list(options).index("C00001") if "C00001" in options else 0)
    with db() as s:
        p = build_portfolio(s, cid, today)
    if not p.positions:
        st.info("No mutual fund holdings as of today.")
    else:
        c = st.columns(5)
        c[0].metric("Invested (cost of units held)", format_inr(p.invested))
        c[1].metric("Current value", format_inr(p.value))
        c[2].metric("Absolute return", f"{p.abs_return_pct}%")
        c[3].metric("XIRR", f"{p.xirr_pct}%" if p.xirr_pct is not None else "—")
        c[4].metric("Extra yearly cost of regular plans", format_inr(p.extra_cost_regular_yearly))
        g1, g2 = st.columns(2)
        g1.plotly_chart(px.pie(pd.DataFrame({"Asset class": list(p.allocation),
                                             "Value": [float(v) for v in p.allocation.values()]}),
                               names="Asset class", values="Value", title="Asset allocation", hole=0.4),
                        width="stretch")
        g2.plotly_chart(px.pie(pd.DataFrame({"Category": list(p.by_category),
                                             "Value": [float(v) for v in p.by_category.values()]}),
                               names="Category", values="Value", title="By category", hole=0.4),
                        width="stretch")
        data_table([{"Scheme": x.name, "Category": x.category, "Units": float(x.units), "NAV": float(x.nav),
                     "Cost": x.cost, "Value": x.value, "Return %": float(x.abs_return_pct or 0),
                     "TER %": float(x.ter_pct), "Direct TER %": float(x.direct_ter_pct or 0),
                     "Yearly TER cost": x.ter_cost_yearly,
                     "Direct-plan cost": x.direct_ter_cost_yearly} for x in p.positions],
                   key="m3_pf", money_cols=("Cost", "Value", "Yearly TER cost", "Direct-plan cost"))
        st.download_button("Download portfolio review (PDF)", icon=":material/download:", data= build_pdf(p), file_name=f"portfolio_review_{cid}.pdf",
                           mime="application/pdf", type="primary")
        st.caption("Factual summary only: no fund recommendations.")
