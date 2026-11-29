"""OpsPilot entry point: `streamlit run app/Home.py`.

Renders the banner and the navy rail once, then routes to the pages the current role may see
(st.navigation). The default page is the Daily Ops Brief.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import components  # noqa: F401  (adds the project root to sys.path)
import streamlit as st
from components.ui import (
    amount_boxes,
    badge,
    db,
    ledger_rows,
    page_header,
    render_chrome,
    sim_dateline,
)

from opspilot.core import clock
from opspilot.core.formatting import format_date_long, format_datetime, format_inr
from opspilot.core.models import DailyBrief
from opspilot.core.roles import (
    MODULES,
    PAGE_APPROVALS,
    PAGE_AUDIT,
    PAGE_CLIENT_360,
    PAGE_RULES,
    can_view_page,
)
from opspilot.jobs.run_daily import advance_one_day, advance_to, run_for_date

st.set_page_config(page_title="OpsPilot", page_icon=str(Path(__file__).parent / "static" / "favicon.svg"),
                   layout="wide")

# Module pages: path, title, Material icon
MODULE_PAGES = {
    "M1": ("pages/10_KYC_Onboarding.py", "KYC & Onboarding", ":material/badge:"),
    "M2": ("pages/11_RMS_Margin.py", "RMS & Margin", ":material/shield:"),
    "M3": ("pages/12_MF_SIP_Desk.py", "MF & SIP Desk", ":material/savings:"),
    "M4": ("pages/13_IPO_Bonds_Desk.py", "IPO & Bonds Desk", ":material/gavel:"),
    "M5": ("pages/14_Research_Distribution.py", "Research Distribution", ":material/article:"),
    "M6": ("pages/15_Support_Copilot.py", "Support Copilot", ":material/support_agent:"),
    "M7": ("pages/16_Back_Office.py", "Back Office", ":material/inventory_2:"),
    "M8": ("pages/17_Partner_Desk.py", "Partner Desk", ":material/handshake:"),
    "M9": ("pages/18_Compliance_Watch.py", "Compliance Watch", ":material/policy:"),
    "M10": ("pages/19_Renewals.py", "Renewals", ":material/event_repeat:"),
}
SEV_ORDER = ["critical", "high", "warning", "info"]


def brief_page() -> None:
    user = st.session_state["_user"]
    page_objs = st.session_state["_pages"]
    with db() as s:
        today = clock.get_today(s)
        now = clock.sim_now(s)
        brief = s.get(DailyBrief, today)
        payload = brief.payload if brief else None
        generated = brief.generated_at if brief else None

    head, ctrl = st.columns([1.35, 1], vertical_alignment="bottom")
    with head:
        page_header("Daily Ops Brief",
                    f"Every desk's checks for the day, with the drafts waiting for a human. "
                    f"Viewing as {user.name}, {user.role_label}.",
                    f"{sim_dateline(today, now)} IST · last run "
                    f"{format_datetime(generated) if generated else 'not yet'}")
    if user.can_change_settings:
        with ctrl:
            c1, c2 = st.columns(2)
            if c1.button("Advance one day", type="primary", width="stretch", icon=":material/skip_next:"):
                with db() as s:
                    new = advance_one_day(s, user)
                st.toast(f"Moved to {format_date_long(new)} and ran the daily job.")
                st.rerun()
            if c2.button("Re-run today's job", width="stretch", icon=":material/refresh:"):
                with db() as s:
                    run_for_date(s, today)
                st.rerun()
            c3, c4 = st.columns(2)
            target = c3.date_input("Advance to (DD/MM/YYYY)", today + timedelta(days=30), min_value=today,
                                   format="DD/MM/YYYY")
            if c4.button("Advance to date", width="stretch", disabled=target <= today,
                         icon=":material/fast_forward:"):
                bar = st.progress(0.0, text="Running the daily job for each day…")
                total = (target - today).days

                def tick(d):  # noqa: ANN001
                    bar.progress((d - today).days / total, text=f"Ran {format_date_long(d)}")

                with db() as s:
                    advance_to(s, target, user, tick)
                st.rerun()

    if payload is None:
        st.markdown('<div class="op-note">The daily job has not run for this date yet. An admin can '
                    'run it with <b>Re-run today\'s job</b>, or from the terminal with '
                    '<code>python -m opspilot.jobs.run_daily</code>.</div>', unsafe_allow_html=True)
        return

    kp = payload.get("kpis", {})
    within = kp.get("ticket_within_sla", {}).get("count", 0)
    breached = kp.get("ticket_breached", {}).get("count", 0)
    amount_boxes([
        ("SIPs saved", str(kp.get("sip_saved", {}).get("count", 0)),
         "Next debit succeeded after a high-priority bounce · month to date"),
        ("Shortfalls resolved", str(kp.get("shortfall_resolved", {}).get("count", 0)),
         "Margin covered by the next trading day · month to date"),
        ("Penalties avoided", format_inr(kp.get("shortfall_resolved", {}).get("value", "0")),
         "Exchange penalty incl. GST not levied · month to date"),
        ("Tickets within SLA", f"{(100 * within / (within + breached)):.0f}%" if within + breached else "—",
         f"{within} within · {breached} breached"),
        ("IPO mandates", f"{kp.get('ipo_completed', {}).get('count', 0)}<small> done / </small>"
                         f"{kp.get('ipo_missed', {}).get('count', 0)}<small> missed</small>",
         "UPI mandate approved before the 5 pm cut-off"),
    ])

    sections = payload.get("sections", {})
    visible = [m for m in sorted(sections, key=lambda c: (len(c), c)) if m in user.modules]
    if not visible:
        st.markdown('<div class="op-note">No desk reports to your role. Switch role in the rail to see '
                    'another desk.</div>', unsafe_allow_html=True)
    left, right = st.columns(2, gap="medium")
    for i, mod in enumerate(visible):
        sec = sections[mod]
        sevs = sec.get("by_severity", {})
        tags = "".join(badge(s_, sevs[s_]) for s_ in SEV_ORDER if s_ in sevs) or \
            '<span class="op-sev op-sev--info">No alerts</span>'
        lines = [(line.get("severity") if isinstance(line, dict) else None,
                  line["text"] if isinstance(line, dict) else str(line)) for line in sec.get("lines", [])]
        with (left if i % 2 == 0 else right), st.container(border=True):
            t, link = st.columns([3, 1], vertical_alignment="center")
            t.markdown(f'<div class="op-desk-title"><h3>{MODULES.get(mod, mod)}</h3></div>',
                       unsafe_allow_html=True)
            if mod in page_objs:
                link.page_link(page_objs[mod], label="Review", icon=":material/arrow_forward:")
            st.markdown(f'<div class="op-desk-title" style="margin-top:-.35rem"><div class="tags">{tags}</div></div>',
                        unsafe_allow_html=True)
            st.markdown(ledger_rows(lines or [(None, "Nothing to report today.")]), unsafe_allow_html=True)

    n = payload.get("pending_drafts", 0)
    with st.container(border=True):
        c1, c2 = st.columns([4, 1.2], vertical_alignment="center")
        c1.markdown(f'<div class="op-desk-title"><h3>{n:,} drafts awaiting approval</h3></div>'
                    '<div style="color:var(--muted);font-size:.88rem;margin-top:.25rem">Nothing reaches a '
                    'client until someone with the right role approves it.</div>', unsafe_allow_html=True)
        if "approvals" in page_objs:
            c2.page_link(page_objs["approvals"], label="Open Approval Queue", icon=":material/fact_check:")


user = render_chrome()
st.session_state["_user"] = user

page_objs: dict[str, st.Page] = {}
pages = [st.Page(brief_page, title="Daily Ops Brief", icon=":material/today:", default=True)]
if can_view_page(user, PAGE_APPROVALS):
    page_objs["approvals"] = st.Page("pages/01_Approval_Queue.py", title="Approval Queue",
                                     icon=":material/fact_check:")
    pages.append(page_objs["approvals"])
if can_view_page(user, PAGE_CLIENT_360):
    pages.append(st.Page("pages/02_Client_360.py", title="Client 360", icon=":material/person_search:"))
module_pages = []
for code, (path, title, icon) in MODULE_PAGES.items():
    if code in user.modules:
        page_objs[code] = st.Page(path, title=title, icon=icon)
        module_pages.append(page_objs[code])
admin_pages = []
if can_view_page(user, PAGE_AUDIT):
    admin_pages.append(st.Page("pages/90_Audit_Log.py", title="Audit Log", icon=":material/history:"))
if can_view_page(user, PAGE_RULES):
    admin_pages.append(st.Page("pages/91_Rules_and_Settings.py", title="Rules & Settings",
                               icon=":material/tune:"))
admin_pages.append(st.Page("pages/99_About.py", title="About", icon=":material/info:"))
st.session_state["_pages"] = page_objs

nav_sections = {"Operations": pages}
if module_pages:
    nav_sections["Desks"] = module_pages
nav_sections["Governance"] = admin_pages
st.navigation(nav_sections, expanded=True).run()
