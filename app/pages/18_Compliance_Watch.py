"""M9 Compliance Watch: review extracted circulars, approve -> tasks. Config never auto-changes."""

from __future__ import annotations

import json

import components  # noqa: F401
import streamlit as st
from components.ui import current_user, data_table, db, esc, page_header
from pydantic import ValidationError
from sqlalchemy import func, select

from opspilot.core import audit, clock
from opspilot.core.ai.graphs.compliance_graph import CircularExtraction
from opspilot.core.models import Circular, Task
from opspilot.core.roles import can_approve
from opspilot.modules import compliance as m9

MAX_UPLOAD_MB = 2

user = current_user()
if "M9" not in user.modules:
    st.warning("Your role cannot view Compliance Watch.")
    st.stop()

page_header("Compliance Watch", "Circulars (fictional SAMPLES or uploads) are scanned for prompt "
            "injection, extracted into structured JSON, reviewed by the compliance officer and "
            "turned into tasks. Suggested config changes are never applied automatically.")
with db() as s:
    today = clock.get_today(s)
    circs = s.execute(select(Circular).where(Circular.date <= today).order_by(Circular.date.desc())).scalars().all()
    tasks = s.execute(select(Task).order_by(Task.due_date)).scalars().all()

tabs = st.tabs(["Review", "All circulars", "Tasks", "Upload"])
with tabs[0]:
    pending = [c for c in circs if c.review_status == "new"]
    if not pending:
        st.success("No circulars waiting for review.")
    else:
        cid = st.selectbox("Circular", [c.circular_id for c in pending],
                           format_func=lambda i: next(f"{c.issuer} · {c.date:%d %b} · {c.title}" for c in pending
                                                      if c.circular_id == i))
        with db() as s:
            c = s.execute(select(Circular).where(Circular.circular_id == cid)).scalar_one()
            ex = c.extraction or m9.extract_circular(s, c)
            text = c.text
        if ex["injection_flagged"]:
            st.markdown('<div class="op-warn"><b>Suspicious instructions found in this document.</b> '
                        "They were treated as data and not followed: " + "; ".join(ex["injection_reasons"])
                        + ". Review manually before creating tasks.</div>", unsafe_allow_html=True)
        if ex.get("errors"):
            st.warning("Schema problems: " + "; ".join(ex["errors"]))
        left, right = st.columns(2)
        left.markdown("**Circular text (untrusted)**")
        left.markdown(f'<div class="op-source">{esc(text)}</div>', unsafe_allow_html=True)
        right.markdown(f"**Extraction** (generator: {ex.get('generator', 'template')}) — edit before approving")
        edited = right.text_area("json", json.dumps(ex["data"], indent=2, default=str), height=380,
                                 label_visibility="collapsed", key=f"ex_{cid}")
        keys = ex["data"].get("config_keys_possibly_affected", [])
        if keys:
            st.info("Config impact (suggestion only, never applied automatically): review "
                    + ", ".join(f"`{k}`" for k in keys) + " in config/rules.yaml.")
        allowed = can_approve(user, "M9")
        if st.button("Approve review and create tasks", type="primary", icon=":material/task_alt:", disabled=not allowed):
            try:
                data = json.loads(edited)
                CircularExtraction.model_validate(data)
                with db() as s:
                    c = s.execute(select(Circular).where(Circular.circular_id == cid)).scalar_one()
                    created = m9.approve_review(s, c, data, user)
                st.success(f"Reviewed. {len(created)} task(s) created.")
                st.rerun()
            except (json.JSONDecodeError, ValidationError) as e:
                st.error(f"The JSON is not valid: {e}")
        if not allowed:
            st.caption("Only the compliance officer (or admin) can approve.")
with tabs[1]:
    data_table([{"ID": c.circular_id, "Issuer": c.issuer, "Date": c.date, "Title": c.title,
                 "Source": c.source, "Review": c.review_status,
                 "Flagged": "SUSPICIOUS" if (c.extraction or {}).get("injection_flagged") else ""} for c in circs],
               key="m9_all")
with tabs[2]:
    data_table([{"Task": t.task_id, "Module": t.module, "Title": t.title, "Owner role": t.owner_role,
                 "Due": t.due_date, "Status": t.status, "Source": t.source,
                 "Overdue": "yes" if t.due_date and t.due_date < today and t.status == "open" else ""}
                for t in tasks], key="m9_tasks", empty="No tasks yet. Approve a circular review.")
with tabs[3]:
    st.caption(f"PDF or text only, max {MAX_UPLOAD_MB} MB. Uploaded text is untrusted and scanned for "
               "prompt injection.")
    up = st.file_uploader("Circular file", type=["pdf", "txt", "md"])
    issuer = st.selectbox("Issuer", ["SEBI", "NSE", "BSE", "MCX", "NSDL", "CDSL"])
    title = st.text_input("Title")
    if up and title and st.button("Add circular", disabled=not can_approve(user, "M9")):
        if up.size > MAX_UPLOAD_MB * 1024 * 1024:
            st.error("File too large.")
        else:
            if up.name.lower().endswith(".pdf"):
                from pypdf import PdfReader  # noqa: PLC0415

                try:
                    text = "\n".join((p.extract_text() or "") for p in PdfReader(up).pages[:50])
                except Exception:
                    text = ""
            else:
                text = up.read().decode("utf-8", errors="replace")
            if not text.strip():
                st.error("No readable text found in the file.")
            else:
                with db() as s:
                    n = s.execute(select(func.count()).select_from(Circular)).scalar_one()
                    c = Circular(circular_id=f"CIR{n + 1:03d}", issuer=issuer, date=today, title=title[:240],
                                 text=text[:50000], source="upload", review_status="new")
                    s.add(c)
                    s.flush()
                    m9.extract_circular(s, c)
                    audit.log(s, "circular_uploaded", user, "circular", c.circular_id)
                st.success("Uploaded and extracted. Review it in the Review tab.")
