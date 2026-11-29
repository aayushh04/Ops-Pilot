"""M1 Onboarding & KYC Checker."""

from __future__ import annotations

import components  # noqa: F401
import streamlit as st
from components.ui import current_user, data_table, db, page_header
from sqlalchemy import select

from opspilot.core import clock
from opspilot.core.config import rule
from opspilot.core.formatting import mask_pan
from opspilot.core.models import Client, KycApplication
from opspilot.core.roles import can_approve
from opspilot.core.rules.kyc import name_match_score
from opspilot.modules import kyc as m1

user = current_user()
if "M1" not in user.modules:
    st.warning("Your role cannot view KYC & onboarding.")
    st.stop()

page_header("Onboarding & KYC Checker", "Application checks (PAN format, documents, F&O income "
            "proof, PAN-vs-bank name match, duplicate PAN), dormant accounts and closure blockers.")
with db() as s:
    today = clock.get_today(s)
    apps = m1.assess_applications(s, today)
    dormant = s.execute(select(Client).where(Client.account_status == "dormant")
                        .order_by(Client.last_trade_date)).scalars().all()
    closures = m1.closure_checks(s, today)

pipeline = {st_: sum(1 for a, _ in apps if a.status == st_) for st_ in ("submitted", "flagged", "approved", "rejected")}
k = st.columns(4)
for col, (label, n) in zip(k, pipeline.items(), strict=True):
    col.metric(label.title(), n)

tabs = st.tabs(["Application pipeline", "Dormant accounts", "Closure checks"])
with tabs[0]:
    st.caption(f"Name match: rapidfuzz token_sort_ratio, threshold {rule('kyc.name_match_threshold')}. "
               f"Required documents: {', '.join(rule('kyc.required_docs'))}.")
    data_table([{"App": a.app_id, "Applicant": a.applicant_name, "PAN": mask_pan(a.pan) if len(a.pan) == 10 else a.pan,
                 "Segments": ", ".join(a.segments_requested), "Submitted": a.submitted_at, "Status": a.status,
                 "Name match": round(name_match_score(a.name_on_pan, a.name_on_bank)),
                 "Flags": "; ".join(f.message for f in flags) or "—"} for a, flags in apps], key="m1_apps")
    pending = [a for a, _ in apps if a.status in ("submitted", "flagged")]
    if pending and can_approve(user, "M1"):
        pick = st.selectbox("Decide application", [a.app_id for a in pending])
        c1, c2 = st.columns(2)
        for col, ok, label in ((c1, True, "Approve"), (c2, False, "Reject")):
            if col.button(label, key=f"k_{label}"):
                with db() as s:
                    a = s.execute(select(KycApplication).where(KycApplication.app_id == pick)).scalar_one()
                    m1.decide_application(s, a, ok, user)
                st.rerun()
with tabs[1]:
    st.caption(f"No trade for {rule('kyc.inactive_after_months')} months → marked dormant, re-KYC needed. "
               "Reminder drafts are in the Approval Queue.")
    data_table([{"Client": c.name, "ID": c.client_id, "KYC": c.kyc_status, "City": c.city} for c in dormant],
               key="m1_dorm", empty="No dormant accounts.")
with tabs[2]:
    data_table([{"Request": cr.request_id, "Client": c.name, "Requested": cr.requested_at, "Status": cr.status,
                 "Blockers": "; ".join(b) or "none — ready to close"} for cr, c, b in closures],
               key="m1_close", empty="No closure requests.")
