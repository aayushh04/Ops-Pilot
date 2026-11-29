"""Client 360: one client, every module, as of simulated today. PAN and phone are masked."""

from __future__ import annotations

import components  # noqa: F401
import pandas as pd
import streamlit as st
from components.ui import current_user, data_table, db, debit_dots, page_header

from opspilot.core import clock
from opspilot.core.client360 import build, search_clients
from opspilot.core.formatting import format_inr
from opspilot.data_gen.fixtures import CLIENTS as FIXTURES

FIXTURE_STORIES = {k: v["story"] for k, v in FIXTURES.items()}  # demo scenarios, starred
user = current_user()
page_header("Client 360", "Everything about one client across all modules, as of simulated today."
            + (" Showing your own clients only." if user.own_clients_only else ""))

c1, c2 = st.columns([2, 3])
query = c1.text_input("Search by name or client ID", placeholder="e.g. Rahul or C00001")
with db() as s:
    matches = search_clients(s, query, user)
    today = clock.get_today(s)
if not matches:
    st.info("No clients match.")
    st.stop()
labels = {cl.client_id: f"{cl.client_id} · {cl.name}"
          + (f"  · demo scenario: {FIXTURE_STORIES[cl.client_id]}" if cl.client_id in FIXTURE_STORIES else "")
          for cl in matches}
cid = c2.selectbox("Client", list(labels), format_func=labels.get)

with db() as s:
    r = build(s, cid, today)

st.subheader(f"{r.profile['Name']} ({cid})")
k = st.columns(5)
k[0].metric("Ledger balance", format_inr(r.ledger_balance))
k[1].metric("Equity holdings", format_inr(sum(h["Value"] for h in r.holdings)))
k[2].metric("MF value", format_inr(sum(m["Current value"] for m in r.mf_holdings)))
k[3].metric("Open alerts", sum(1 for a in r.alerts if a["Status"] == "open"))
k[4].metric("Tickets", len(r.tickets))

tabs = st.tabs(["Profile", "Timeline", "Ledger", "Holdings", "F&O", "Mutual funds & SIPs", "IPOs",
                "Products", "Payouts", "Tickets", "Alerts, drafts & outcomes"])
with tabs[0]:
    st.table(pd.DataFrame({"Field": list(r.profile),
                           "Value": [f"{v:%d %b %Y}" if hasattr(v, "strftime") else ("—" if v is None else str(v))
                                     for v in r.profile.values()]}))
with tabs[1]:
    data_table([{"Date": e["date"], "Module": e["module"], "Event": e["event"]} for e in r.timeline],
               key="c360_tl", empty="No events yet.")
with tabs[2]:
    data_table(r.ledger, key="c360_ledger", money_cols=("Amount", "Balance"))
with tabs[3]:
    data_table(r.holdings, key="c360_hold", money_cols=("Avg cost", "LTP", "Value"),
               empty="No equity holdings.")
with tabs[4]:
    data_table(r.fno_positions, key="c360_fno", money_cols=("Avg price", "Settlement price", "MTM"),
               empty="No open F&O positions today.")
with tabs[5]:
    data_table(r.mf_holdings, key="c360_mf", money_cols=("NAV", "Current value", "Net invested"),
               empty="No mutual fund holdings.")
    st.markdown("**SIPs** (dots = last 12 debits: green success, red failed)")
    if not r.sips:
        st.info("No SIPs.")
    for sp in r.sips:
        st.markdown(f"`{sp['SIP']}` {sp['Scheme']} · {format_inr(sp['Amount'])} on day {sp['Day']} · "
                    f"**{sp['Status (as of today)']}**<br>{debit_dots(sp['debits'])}",
                    unsafe_allow_html=True)
with tabs[6]:
    data_table(r.ipo_applications, key="c360_ipo", money_cols=("Amount blocked",),
               empty="No IPO applications.")
with tabs[7]:
    data_table(r.products, key="c360_prod", money_cols=("Amount",), empty="No FD/NCD/insurance/NPS.")
with tabs[8]:
    data_table(r.payouts, key="c360_po", money_cols=("Amount",), empty="No payouts.")
with tabs[9]:
    data_table(r.tickets, key="c360_tk", empty="No tickets.")
with tabs[10]:
    st.markdown("**Alerts**")
    data_table(r.alerts, key="c360_al", empty="No alerts yet.")
    st.markdown("**Drafts**")
    data_table(r.drafts, key="c360_dr", empty="No drafts yet.")
    st.markdown("**Outcomes**")
    data_table(r.outcomes, key="c360_oc", money_cols=("Value",), empty="No outcomes yet.")
