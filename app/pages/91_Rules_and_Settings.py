"""Rules (read-only view of config/rules.yaml) and demo settings (admin only)."""

from __future__ import annotations

from datetime import time

import components  # noqa: F401
import streamlit as st
import yaml
from components.ui import current_user, db, page_header

from opspilot.core import audit, clock
from opspilot.core.config import META_KEYS, get_settings, load_rules
from opspilot.core.db import dispose_engine
from opspilot.core.framework_test import create_test_alert
from opspilot.jobs.run_daily import run_for_date

user = current_user()
page_header("Rules & Settings")
tab_rules, tab_settings = st.tabs(["Rules (read-only)", "Settings"])

with tab_rules:
    st.warning("Demo values. Verify against current SEBI, exchange and AMC rules before relying "
               "on them.")
    st.caption("Source of truth: `config/rules.yaml`. Rules are never changed from the UI, and "
               "never changed automatically (e.g. by a circular).")
    if "rules_viewed" not in st.session_state:
        with db() as s:
            audit.log(s, "rules_viewed", user, "config", "rules.yaml")
        st.session_state.rules_viewed = True
    for block, body in load_rules().items():
        with st.expander(f"**{block}** — {body.get('note', '')}", expanded=block in ("sip", "margin")):
            st.markdown(f"Source: *{body['source']}* · Verified on: *{body['verified_on']}*")
            values = {k: v for k, v in body.items() if k not in META_KEYS}
            st.code(yaml.safe_dump(values, sort_keys=False, allow_unicode=True), language="yaml")

with tab_settings:
    if not user.can_change_settings:
        st.info(f"{user.role_label} has read-only access. Settings can be changed by the Admin "
                "demo user.")
    disabled = not user.can_change_settings
    with db() as s:
        today = clock.get_today(s)
        sim_t = clock.get_sim_time(s)

    st.subheader("Simulated clock")
    c1, c2, c3 = st.columns([1, 1, 1])
    new_day = c1.date_input("Simulated today", today, disabled=disabled)
    new_time = c2.time_input("Simulated time of day", sim_t, step=900, disabled=disabled)
    if c3.button("Apply", disabled=disabled):
        with db() as s:
            clock.set_today(s, new_day)
            clock.set_sim_time(s, new_time if isinstance(new_time, time) else sim_t)
            audit.log(s, "settings_changed", user, "app_setting", "sim_clock",
                      before={"sim_today": today, "sim_time": sim_t.strftime("%H:%M")},
                      after={"sim_today": new_day, "sim_time": new_time.strftime("%H:%M")})
            run_for_date(s, new_day)
        st.success("Clock updated and daily job run.")
        st.rerun()

    st.subheader("AI mode")
    cfg = get_settings()
    st.write(f"Provider: **{cfg.llm_provider}** · model: `{cfg.llm_model}` · API key present: "
             f"**{'yes' if cfg.anthropic_api_key_present else 'no'}** → "
             f"{'LLM drafting enabled' if cfg.llm_enabled else 'template mode (no API key needed)'}")
    st.caption("Set LLM_PROVIDER=anthropic and ANTHROPIC_API_KEY in .env to enable LLM wording. "
               "Numbers always come from rules; LLM drafts must pass the grounding check.")

    st.subheader("Framework test")
    st.caption("Creates one info-level test alert and template draft for Rahul Mehta, so the "
               "alert → draft → approve → outbox → audit flow can be tried before modules exist.")
    if st.button("Create test alert + draft", disabled=disabled):
        with db() as s:
            alert, draft = create_test_alert(s, "C00001", user)
        st.success(f"Alert #{alert.alert_id} and draft #{draft.draft_id} created. "
                   "Open the Approval Queue.")

    st.subheader("Regenerate synthetic data")
    st.caption("Wipes the database (including the audit log) and rebuilds it deterministically.")
    g1, g2 = st.columns(2)
    seed = g1.number_input("Seed", value=42, step=1, disabled=disabled)
    n = g2.number_input("Clients", value=500, min_value=100, max_value=5000, step=100,
                        disabled=disabled)
    confirm = st.checkbox("I understand this deletes all current data", disabled=disabled)
    if st.button("Regenerate", disabled=disabled or not confirm, type="primary"):
        from opspilot.data_gen.generate import generate  # noqa: PLC0415

        with st.spinner("Generating…"):
            dispose_engine()
            counts = generate(int(seed), int(n))
            with db() as s:
                audit.log(s, "data_regenerated", user, "database", None,
                          after={"seed": int(seed), "clients": int(n),
                                 "rows": sum(counts.values())})
                run_for_date(s, clock.get_today(s))
        st.success(f"Regenerated {sum(counts.values()):,} rows.")
