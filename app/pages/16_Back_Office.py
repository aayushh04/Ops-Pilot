"""M7 Back Office & Statements."""

from __future__ import annotations

import components  # noqa: F401
import streamlit as st
from components.ui import current_user, data_table, db, page_header
from sqlalchemy import select

from opspilot.core import audit, clock
from opspilot.core.formatting import format_inr
from opspilot.core.models import Client
from opspilot.core.reports.client_statement import build_statement, bulk_statements_zip
from opspilot.core.rules.back_office import contract_note_deadline, payout_deadline
from opspilot.modules import back_office as m7

user = current_user()
if "M7" not in user.modules:
    st.warning("Your role cannot view the back office.")
    st.stop()

page_header("Back Office & Statements", "Contract-note SLA, delayed payouts, running-account "
            "settlement and client statements with an indicative capital-gains statement.")
with db() as s:
    today = clock.get_today(s)
    notes = m7.late_contract_notes(s, today)
    pays = m7.delayed_payouts(s, today)
    sett = m7.settlement_due(s, today)
    clients = dict(s.execute(select(Client.client_id, Client.name).order_by(Client.client_id)).all())

k = st.columns(3)
k[0].metric("Delayed payouts", len(pays))
k[1].metric("Late contract notes (7 days)", len(notes))
k[2].metric("Next settlement run", f"{sett[0].date:%a %d %b}" if sett else "—",
            f"{len(sett)} clients · {format_inr(sum(x.balance for x in sett))}" if sett else None)

tabs = st.tabs(["Payouts", "Contract notes", "Running-account settlement", "Statements"])
with tabs[0]:
    data_table([{"Payout": p.payout_id, "Client": c.name, "Amount": p.amount, "Requested": p.requested_at,
                 "Due by": payout_deadline(p.requested_at), "Status": "requested (delayed)"}
                for p, c in pays], key="m7_pay", money_cols=("Amount",),
               empty="No delayed payouts.")
with tabs[1]:
    data_table([{"Trade": t.trade_id, "Client": c.name, "Trade date": t.trade_date, "Symbol": t.symbol,
                 "Deadline": contract_note_deadline(t.trade_date),
                 "Sent at": t.contract_note_sent_at or "NOT SENT"} for t, c in notes],
               key="m7_cn", empty="All contract notes sent on time.")
with tabs[2]:
    st.caption("Settlement = first Friday of the month (monthly clients) or of Jan/Apr/Jul/Oct "
               "(quarterly). Credit balances are returned to the client's bank.")
    data_table([{"Client": x.client.name, "ID": x.client.client_id, "Frequency": x.client.settlement_frequency,
                 "Settlement date": x.date, "Credit balance": x.balance} for x in sett],
               key="m7_sett", money_cols=("Credit balance",), empty="No settlement due.")
with tabs[3]:
    cid = st.selectbox("Client", list(clients), format_func=lambda c: f"{c} · {clients[c]}",
                       index=list(clients).index("C00004"))
    with db() as s:
        cg = m7.capital_gains(s, cid, today)
    st.markdown(f"**Capital gains, tax year {cg.tax_year}** (indicative, not tax advice)")
    data_table(cg.rows, key="m7_cg", money_cols=("Buy NAV", "Sell NAV", "Gain"),
               empty="No mutual fund units sold this tax year.")
    t = cg.equity_tax
    c = st.columns(5)
    c[0].metric("Equity STCG", format_inr(t.stcg))
    c[1].metric("Equity LTCG", format_inr(t.ltcg))
    c[2].metric("LTCG taxable (above exemption)", format_inr(t.ltcg_taxable))
    c[3].metric("Indicative equity tax incl. cess", format_inr(t.total))
    c[4].metric("Debt/hybrid gains (slab rate)", format_inr(cg.debt_gains))
    if st.button("Generate statement PDF"):
        with db() as s:
            pdf = build_statement(s, cid, today)
            audit.log(s, "statement_generated", user, "client", cid)
        st.download_button("Download statement (PDF)", pdf, icon=":material/download:", file_name=f"statement_{cid}.pdf",
                           mime="application/pdf")
    st.divider()
    st.markdown("**Bulk statements** (zip)")
    picks = st.multiselect("Clients", list(clients), default=["C00001", "C00004", "C00008"],
                           format_func=lambda c: f"{c} · {clients[c]}")
    if st.button("Generate zip", disabled=not picks):
        with db() as s:
            z = bulk_statements_zip(s, picks, today)
            audit.log(s, "statements_bulk_generated", user, "client", None, after={"clients": picks})
        st.download_button("Download statements (zip)", z, icon=":material/download:", file_name=f"statements_{today}.zip", mime="application/zip")
