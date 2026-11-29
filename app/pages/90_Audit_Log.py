"""Audit Log: append-only record of every state change, with filters and CSV export."""

from __future__ import annotations

import json

import components  # noqa: F401
import streamlit as st
from components.ui import data_table, db, page_header
from sqlalchemy import select

from opspilot.core.models import AuditLog

page_header("Audit Log", "Append-only. Every draft, approval, rejection, setting change, data "
            "regeneration and role switch is recorded here.")

with db() as s:
    rows = s.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(5000)).scalars().all()

if not rows:
    st.info("The audit log is empty.")
    st.stop()

f1, f2, f3 = st.columns(3)
actions = f1.multiselect("Action", sorted({r.action for r in rows}))
users = f2.multiselect("User", sorted({r.user for r in rows}))
etypes = f3.multiselect("Entity type", sorted({r.entity_type for r in rows if r.entity_type}))
dates = sorted({r.ts.date() for r in rows})
d0, d1 = st.select_slider("Date range (real time)", options=dates, value=(dates[0], dates[-1])) \
    if len(dates) > 1 else (dates[0], dates[0])

out = [
    {"ID": r.id, "Time": r.ts, "Sim date": r.sim_date, "User": r.user, "Role": r.role,
     "Action": r.action, "Entity": r.entity_type or "", "Entity ID": r.entity_id or "",
     "Before": json.dumps(r.before, ensure_ascii=False) if r.before else "",
     "After": json.dumps(r.after, ensure_ascii=False) if r.after else ""}
    for r in rows
    if (not actions or r.action in actions) and (not users or r.user in users)
    and (not etypes or r.entity_type in etypes) and d0 <= r.ts.date() <= d1
]
data_table(out, key="audit", empty="No entries for these filters.", height=520)
