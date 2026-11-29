"""M8 Partner Desk."""

from __future__ import annotations

import components  # noqa: F401
import pandas as pd
import streamlit as st
from components.ui import current_user, data_table, db, page_header

from opspilot.core import audit, clock
from opspilot.core.formatting import format_inr
from opspilot.core.reports.partner_statement import build_partner_statement
from opspilot.modules import partners as m8

user = current_user()
if "M8" not in user.modules:
    st.warning("Your role cannot view the partner desk.")
    st.stop()

page_header("Partner Desk", "Authorised persons and channel partners: activity, monthly payouts "
            "(revenue share minus TDS), win-back lists and onboarding.")
with db() as s:
    today = clock.get_today(s)
    sts = m8.stats(s, today)
month = m8.prev_month(today)

tabs = st.tabs(["Overview", "Partner detail & payout", "Onboarding checklist"])
with tabs[0]:
    rows = []
    for x in sts:
        p = x.last_month_payout(today)
        rows.append({"Partner": x.partner.name, "ID": x.partner.partner_id, "Type": x.partner.type,
                     "Status": x.partner.status, "Clients": len(x.clients), "Active clients": x.active_clients,
                     f"Brokerage {month:%b}": p.gross_brokerage, "Share %": float(x.partner.revenue_share_pct),
                     "Net payout": p.net, "MF AUM": x.mf_aum, "SIP book / month": x.sip_book,
                     "New clients (YTD)": x.new_clients_ytd,
                     "Falling activity": "yes" if m8.falling(x, today) else ""})
    data_table(rows, key="m8_all", money_cols=(f"Brokerage {month:%b}", "Net payout", "MF AUM", "SIP book / month"))
with tabs[1]:
    names = {x.partner.partner_id: x.partner.name for x in sts}
    pid = st.selectbox("Partner", list(names), format_func=lambda i: f"{i} · {names[i]}")
    x = next(v for v in sts if v.partner.partner_id == pid)
    p = x.last_month_payout(today)
    c = st.columns(4)
    c[0].metric(f"Gross brokerage ({month:%b %Y})", format_inr(p.gross_brokerage))
    c[1].metric(f"Revenue share {p.share_pct}%", format_inr(p.share_amount))
    c[2].metric(f"TDS {p.tds_pct}%", format_inr(p.tds))
    c[3].metric("Net payout", format_inr(p.net))
    if x.brokerage_by_month:
        st.bar_chart(pd.DataFrame({"Brokerage": [float(v) for v in x.brokerage_by_month.values()]},
                                  index=[f"{k:%b %Y}" for k in x.brokerage_by_month]))
    st.markdown(f"**Win-back list** — clients with no trade or SIP in the last {m8.rule('partners.inactive_client_days')} days")
    data_table([{"Client": cl.name, "ID": cl.client_id, "City": cl.city, "Onboarded": cl.onboarding_date}
                for cl in x.inactive], key="m8_inact", empty="Every client is active.")
    if st.button("Generate partner statement PDF"):
        with db() as s:
            pdf = build_partner_statement(x, today)
            audit.log(s, "partner_statement_generated", user, "partner", pid)
        st.download_button("Download partner statement (PDF)", pdf, icon=":material/download:", file_name=f"partner_statement_{pid}_{month:%Y-%m}.pdf",
                           mime="application/pdf")
with tabs[2]:
    for x in [v for v in sts if v.partner.status == "onboarding"]:
        items = m8.onboarding_checklist(x.partner)
        done = sum(ok for _, ok in items)
        st.markdown(f"**{x.partner.name}** ({x.partner.type}) — {done}/{len(items)} complete")
        st.markdown(" · ".join(f"{it.replace('_', ' ')}: {'received' if ok else '**pending**'}" for it, ok in items))
