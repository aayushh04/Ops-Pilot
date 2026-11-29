"""M4 IPO, NCD & Bonds Desk: calendar, closing-day UPI chase list, funnel, rejections,
allotment and listing views."""

from __future__ import annotations

import components  # noqa: F401
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from components.ui import current_user, data_table, db, page_header
from sqlalchemy import select

from opspilot.core import asof, clock
from opspilot.core.config import rule
from opspilot.core.formatting import format_inr, format_time
from opspilot.core.models import Client, ProductHolding
from opspilot.core.rules import ipo as r
from opspilot.modules import ipo as m4

user = current_user()
if "M4" not in user.modules:
    st.warning("Your role cannot view the IPO & Bonds Desk.")
    st.stop()
rm = user.user_id if user.own_clients_only else None

page_header("IPO, NCD & Bonds Desk", "Issue calendar, closing-day UPI chase list, application "
            "funnel, rejections, allotment and listing. Factual only: no subscribe/avoid views.")
st.link_button("Open the IPO Desk Assistant", icon=":material/open_in_new:", url=
               "https://aayushh04-ipo-desk-assistant-automation-tool-home-sys0c1.streamlit.app/")

with db() as s:
    today = clock.get_today(s)
    now = m4.eval_time(s, today)
    ipos = m4.ipos(s)
    apps = m4.load_apps(s, None, rm)
    chase = m4.chase_list(s, now, rm)
by_ipo: dict[str, list] = {}
for x in apps:
    by_ipo.setdefault(x.ipo.ipo_id, []).append(x)

tabs = st.tabs(["Calendar", "Closing-day chase list", "Application funnel", "Rejections",
                "Allotment & listing", "NCDs & FDs"])

with tabs[0]:
    rows = []
    for i in ipos:
        tl = r.timeline(i.close_date)
        rows.append({"IPO": i.ipo_id, "Company": i.company, "Type": i.issue_type,
                     "Status today": asof.ipo_status(i, today), "Opens": i.open_date,
                     "Closes (T)": i.close_date, "Allotment (T+1)": tl.allotment,
                     "Refund/credit (T+2)": tl.unblock, "Listing (T+3)": tl.listing,
                     "Price band": f"₹{i.price_low:,.0f}–{i.price_high:,.0f}", "Lot": i.lot_size,
                     "Issue size (₹ cr)": float(i.issue_size_cr), "Fresh (₹ cr)": float(i.fresh_issue_cr),
                     "OFS (₹ cr)": float(i.ofs_cr), "Our applications": len(by_ipo.get(i.ipo_id, []))})
    data_table(pd.DataFrame(rows), key="m4_cal")
    st.caption("T+n are exchange working days after the closing day (rules.yaml `ipo`).")

with tabs[1]:
    closing = [i for i in ipos if i.close_date == today]
    if not closing:
        st.info("No IPO closes today.")
    for i in closing:
        cut = asof.upi_cutoff(i)
        mins = r.minutes_to_cutoff(now, cut)
        left = f"{mins // 60}h {mins % 60}m left" if mins > 0 else "cut-off passed"
        st.subheader(f"{i.company} closes today · cut-off {format_time(cut)} · {left}")
        st.caption(f"Simulated time now: {format_time(now)}. Change it under Rules & Settings to see "
                   "the countdown move and pending mandates expire after the cut-off.")
        pend = [x for x in chase if x.ipo.ipo_id == i.ipo_id]
        data_table([{"App": x.app.app_id, "Client": x.client.name, "ID": x.client.client_id,
                     "Lots": x.app.lots, "Amount": x.app.amount_blocked,
                     "Submitted": x.app.submitted_at, "Mandate": "PENDING", "Time left": left}
                    for x in pend], key=f"m4_chase_{i.ipo_id}", money_cols=("Amount",),
                   empty="Every mandate for this issue is approved.")
        st.caption(f"{len(pend)} pending · reminder drafts wait in the Approval Queue (critical).")

with tabs[2]:
    choices = [i for i in ipos if by_ipo.get(i.ipo_id) and i.open_date <= today]
    if choices:
        pick = st.selectbox("IPO", choices, format_func=lambda i: f"{i.company} ({asof.ipo_status(i, today)})",
                            index=len(choices) - 1)
        f = m4.funnel(by_ipo[pick.ipo_id], now)
        fig = go.Figure(go.Funnel(y=list(f), x=list(f.values()), textinfo="value+percent initial"))
        fig.update_layout(height=380, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, width="stretch")
    else:
        st.info("No applications yet.")

with tabs[3]:
    decided = [i for i in ipos if by_ipo.get(i.ipo_id) and today >= i.close_date]
    if decided:
        pick = st.selectbox("IPO ", decided, format_func=lambda i: i.company, index=len(decided) - 1)
        br = m4.rejection_breakdown(by_ipo[pick.ipo_id], now)
        if br:
            st.bar_chart(pd.DataFrame({"Applications": br.values()},
                                      index=[r.REJECTION_LABEL.get(k, k) for k in br]))
            data_table([{"Reason": r.REJECTION_LABEL.get(k, k), "Count": v,
                         "Plain-English explanation sent to client": r.REJECTION_TEXT.get(k, "")}
                        for k, v in br.items()], key="m4_rej")
        else:
            st.success("No rejections.")
        if today < pick.allotment_date:
            st.caption("Before allotment only mandate failures are known; bid-level reasons appear at T+1.")

with tabs[4]:
    listed = [i for i in ipos if today >= i.listing_date and i.listing_price]
    data_table([{"Company": i.company, "Listing date": i.listing_date, "Issue price": i.final_issue_price,
                 "Listing price": i.listing_price,
                 "Listing gain %": float(r.listing_gain(i.final_issue_price, i.listing_price, 1)[1]),
                 "Allotted clients": sum(1 for x in by_ipo.get(i.ipo_id, []) if x.app.allotted_shares)}
                for i in listed], key="m4_list", money_cols=("Issue price", "Listing price"),
               empty="No listings yet.")
    if listed:
        pick = st.selectbox("Per-client gain at listing price", listed, format_func=lambda i: i.company,
                            index=len(listed) - 1)
        rows = []
        for x in by_ipo.get(pick.ipo_id, []):
            if x.app.allotted_shares:
                g, p = r.listing_gain(pick.final_issue_price, pick.listing_price, x.app.allotted_shares)
                rows.append({"Client": x.client.name, "Shares": x.app.allotted_shares,
                             "Cost": pick.final_issue_price * x.app.allotted_shares,
                             "Value at listing": pick.listing_price * x.app.allotted_shares,
                             "Gain / loss": g, "Gain %": float(p)})
        data_table(rows, key="m4_gain", money_cols=("Cost", "Value at listing", "Gain / loss"),
                   empty="No allotted clients.")
    allot_today = [i for i in ipos if i.allotment_date == today]
    for i in allot_today:
        st.info(f"Allotment day for {i.company}: allotted / not-allotted / rejection messages are in "
                "the Approval Queue.")

with tabs[5]:
    st.caption("NCD and corporate FD holdings with upcoming maturities. (The synthetic data has no "
               "NCD/FD *application* records yet, so only holdings are tracked here.)")
    with db() as s:
        q = (select(ProductHolding, Client).join(Client, Client.client_id == ProductHolding.client_id)
             .where(ProductHolding.product_type.in_(("ncd", "fd")), ProductHolding.start_date <= today,
                    ProductHolding.maturity_or_renewal_date >= today))
        if rm:
            q = q.where(Client.rm_id == rm)
        prods = s.execute(q.order_by(ProductHolding.maturity_or_renewal_date)).all()
    data_table([{"Client": c.name, "Product": p.product_type.upper(), "Provider": p.provider,
                 "Amount": p.amount, "Matures": p.maturity_or_renewal_date,
                 "Days left": (p.maturity_or_renewal_date - today).days} for p, c in prods],
               key="m4_ncd", money_cols=("Amount",))
    st.caption(f"Total: {format_inr(sum(p.amount for p, _ in prods))} · retail IPO application "
               f"limit for reference ₹{rule('ipo.retail_max_application'):,}.")
