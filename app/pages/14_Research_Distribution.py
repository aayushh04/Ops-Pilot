"""M5 Research Distribution: reformat (never write) analyst notes, hard-check, distribute."""

from __future__ import annotations

from decimal import Decimal

import components  # noqa: F401
import streamlit as st
from components.ui import current_user, data_table, db, page_header
from sqlalchemy import select

from opspilot.core import clock
from opspilot.core.models import ResearchNote
from opspilot.core.roles import can_approve
from opspilot.core.rules import research as r
from opspilot.modules import research as m5

user = current_user()
if "M5" not in user.modules:
    st.warning("Your role cannot view research distribution.")
    st.stop()

page_header("Research Distribution", "OpsPilot only reformats notes written by the (fictional) "
            "registered research analyst. Every number and the rating must match the note exactly, "
            "or distribution is blocked.")
allowed = can_approve(user, "M5")
with db() as s:
    end = clock.end_of_day(clock.get_today(s))
    notes = s.execute(select(ResearchNote).where(ResearchNote.created_at <= end)
                      .order_by(ResearchNote.created_at.desc())).scalars().all()

tabs = st.tabs(["Distribute a note", "All notes", "New note (analyst)"])
with tabs[0]:
    waiting = [n for n in notes if n.status != "distributed"]
    if not waiting:
        st.success("No notes awaiting distribution.")
    else:
        nid = st.selectbox("Note", [n.note_id for n in waiting],
                           format_func=lambda i: next(f"{i} · {n.title}" for n in waiting if n.note_id == i))
        with db() as s:
            n = s.execute(select(ResearchNote).where(ResearchNote.note_id == nid)).scalar_one()
            vers = m5.versions(s, n)
            recipients = m5.distribution_list(s, n)
            f = m5.fields(n)
        st.markdown(f"**Structured fields:** rating **{f.rating}** · target ₹{f.target_price:,} · stop-loss "
                    f"₹{f.stop_loss:,} · suitable for {', '.join(n.suitable_risk_profiles)}")
        edited = {}
        cols = st.columns(3)
        for col, ch in zip(cols, ("sms", "whatsapp", "email"), strict=True):
            edited[ch] = col.text_area(ch.upper(), vers[ch], height=260, key=f"v_{nid}_{ch}")
            probs = r.verify_version(edited[ch], f)
            if probs:
                col.markdown('<div class="op-warn">BLOCKED: ' + "; ".join(probs) + "</div>", unsafe_allow_html=True)
            else:
                col.success("Check passed")
        st.info(f"Distribution list: **{len(recipients)} clients** (research opt-in and a suitable risk profile).")
        any_fail = any(r.verify_version(t, f) for t in edited.values())
        if st.button("Approve and distribute", type="primary", icon=":material/send:", disabled=not allowed or any_fail):
            with db() as s:
                n = s.execute(select(ResearchNote).where(ResearchNote.note_id == nid)).scalar_one()
                sent = m5.distribute(s, n, edited, user)
            st.success(f"Distributed to {sent} clients (simulated).")
            st.rerun()
        if not allowed:
            st.caption("Only the research analyst (or admin) can approve distribution.")
with tabs[1]:
    data_table([{"Note": n.note_id, "Title": n.title, "Rating": n.rating, "Target": n.target_price,
                 "Stop-loss": n.stop_loss, "Suitable": ", ".join(n.suitable_risk_profiles),
                 "Created": n.created_at, "Status": n.status} for n in notes], key="m5_all",
               money_cols=("Target", "Stop-loss"))
with tabs[2]:
    if not allowed:
        st.info("Only the research analyst can create notes.")
    else:
        with st.form("new_note"):
            title = st.text_input("Title (Company: RATING)", "Zenith Steel Ltd: BUY")
            body = st.text_area("Analyst's note")
            rating = st.selectbox("Rating", r.RATINGS)
            c1, c2 = st.columns(2)
            target = c1.number_input("Target price", min_value=1.0, value=700.0)
            sl = c2.number_input("Stop-loss", min_value=1.0, value=560.0)
            profiles = st.multiselect("Suitable risk profiles", ["conservative", "moderate", "aggressive"],
                                      default=["moderate", "aggressive"])
            if st.form_submit_button("Save note") and title and profiles:
                with db() as s:
                    m5.create_note(s, user, title, body, rating, Decimal(str(target)), Decimal(str(sl)), profiles)
                st.success("Saved. Distribute it from the first tab.")
