"""M10 Renewals & Maturities."""

from __future__ import annotations

import components  # noqa: F401
import streamlit as st
from components.ui import current_user, data_table, db, page_header

from opspilot.core import clock
from opspilot.core.config import rule
from opspilot.modules import renewals as m10

user = current_user()
if "M10" not in user.modules:
    st.warning("Your role cannot view renewals.")
    st.stop()
rm = user.user_id if user.own_clients_only else None

page_header("Renewals & Maturities", f"FD/NCD maturities, insurance renewals and NPS Tier I minimum "
            f"contribution, reminded {', '.join(map(str, rule('renewals.remind_days_before')))} days before."
            + (" Your clients only." if rm else ""))
with db() as s:
    today = clock.get_today(s)
    items = m10.due_items(s, today, rm)
k = st.columns(4)
for col, kind, label in zip(k, ("fd", "ncd", "insurance", "nps"), ("FDs", "NCDs", "Insurance", "NPS"), strict=True):
    col.metric(f"{label} due (30 days)", sum(1 for p, _, _ in items if p.product_type == kind))
data_table([{"Client": c.name, "ID": c.client_id, "Product": p.product_type.upper(), "Provider": p.provider,
             "Amount": p.amount, "Due": p.maturity_or_renewal_date,
             "Days left": (p.maturity_or_renewal_date - today).days, "Reminder stage": f"{stage}-day"}
            for p, c, stage in items], key="m10", money_cols=("Amount",), empty="Nothing due in 30 days.")
st.caption("Reminder drafts (factual: product, amount, date, provider) are in the Approval Queue.")
