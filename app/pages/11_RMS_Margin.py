"""M2 RMS & Margin Monitor."""

from __future__ import annotations

import components  # noqa: F401
import streamlit as st
from components.ui import current_user, data_table, db, page_header

from opspilot.core import clock
from opspilot.core.config import rule
from opspilot.core.formatting import format_inr, format_inr_short
from opspilot.modules import rms as m2

user = current_user()
if "M2" not in user.modules:
    st.warning("Your role cannot view RMS.")
    st.stop()

page_header("RMS & Margin Monitor", "Peak-margin shortfalls with the exchange penalty estimate, "
            "square-off priority, collateral and stock-future expiry warnings.")
with db() as s:
    today = clock.get_today(s)
    rows = m2.shortfalls(s, today)
    pos = m2.positions_today(s, today)
    exp = m2.expiry_warnings(s, today)
    coll = m2.collateral_view(s)

k = st.columns(4)
k[0].metric("Clients short today", len(rows))
k[1].metric("Total shortfall", format_inr_short(sum(x.m.shortfall for x in rows)))
k[2].metric("Est. penalty today (incl. GST)", format_inr(sum(x.pen.total for x in rows)))
k[3].metric("Stock futures expiring this month", len(exp))

p = rule("margin.penalty")
with st.expander("How the numbers are calculated", expanded=False):
    st.markdown(
        f"- **Peak required** = highest of the day's {rule('margin.snapshots_per_day')} intraday snapshots.\n"
        "- **Usable** = min(cash + collateral after haircut, 2 × cash) — at least 50% must be cash.\n"
        "- **Shortfall** = max(0, peak required − usable).\n"
        f"- **Rate**: {p['small_rate_pct']}% if shortfall < ₹{p['small_shortfall_max_amount']:,} and "
        f"< {p['small_shortfall_max_pct']}% of required, else {p['large_rate_pct']}%; "
        f"{p['escalated_rate_pct']}% beyond the {p['escalate_after_consecutive_days']}rd consecutive day "
        f"or the {p['escalate_after_days_in_month']}th day in a month; plus {p['gst_pct']}% GST.\n"
        f"- **Big move**: if Nifty moved ≥ {p['big_move_index_pct']}% on day T, a shortfall starting "
        "on T is penalised only if it continues to T+2.\n"
        "- **Priority (0–100)**: shortfall % (up to 50) + consecutive days (10 each, up to 30) + "
        "3-day MTM loss trend (up to 20).")

tabs = st.tabs(["Shortfalls", "F&O positions", "Collateral", "Expiry (physical settlement)"])
with tabs[0]:
    data_table([{"Priority": x.priority, "Client": x.client.name, "ID": x.client.client_id,
                 "Required (peak)": x.m.peak_required, "Cash": x.m.cash,
                 "Collateral": x.m.collateral, "Usable": x.m.usable, "Shortfall": x.m.shortfall,
                 "Shortfall %": float(x.pen.shortfall_pct), "Days in a row": x.consecutive,
                 "Days this month": x.days_in_month, "Rate %": float(x.pen.rate_pct),
                 "Penalty": x.pen.penalty, "GST": x.pen.gst, "Est. penalty incl. GST": x.pen.total,
                 "Note": "big-move exempt" if x.exempt else x.pen.rate_reason} for x in rows],
               key="m2_short", money_cols=("Required (peak)", "Cash", "Collateral", "Usable", "Shortfall",
                                           "Penalty", "GST", "Est. penalty incl. GST"),
               empty="No client is short of margin today.")
    st.caption("Margin-call drafts are in the Approval Queue.")
with tabs[1]:
    data_table([{"Client": c.name, "ID": c.client_id, "Instrument": p_.instrument, "Type": p_.instrument_type,
                 "Lots": p_.lots, "Lot size": p_.lot_size, "Avg price": p_.avg_price,
                 "Settlement": p_.settlement_price, "MTM today": p_.mtm, "Expiry": p_.expiry_date}
                for p_, c in pos], key="m2_pos", money_cols=("Avg price", "Settlement", "MTM today"))
with tabs[2]:
    data_table(coll, key="m2_coll", money_cols=("Market value", "Collateral after haircut"),
               empty="No pledged collateral.")
with tabs[3]:
    st.caption("Stock futures held to expiry are physically settled: longs pay the full contract "
               "value and take delivery; shorts must deliver shares. Warning in the expiry month, "
               "high priority in expiry week.")
    data_table([{"Client": c.name, "Instrument": p_.instrument, "Lots": p_.lots,
                 "Quantity": abs(p_.lots) * p_.lot_size, "Expiry": p_.expiry_date,
                 "Contract value": p_.settlement_price * abs(p_.lots) * p_.lot_size,
                 "Stage": "EXPIRY WEEK" if stage == "week" else "expiry month"}
                for p_, c, stage in exp], key="m2_exp", money_cols=("Contract value",),
               empty="No stock futures expiring this month.")
