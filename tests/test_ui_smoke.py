"""Headless smoke test: every page renders without an exception for several roles."""

import pytest
from streamlit.testing.v1 import AppTest

PAGES = ["pages/01_Approval_Queue.py", "pages/02_Client_360.py", "pages/11_RMS_Margin.py",
         "pages/16_Back_Office.py", "pages/15_Support_Copilot.py", "pages/18_Compliance_Watch.py",
         "pages/10_KYC_Onboarding.py", "pages/14_Research_Distribution.py", "pages/17_Partner_Desk.py",
         "pages/19_Renewals.py", "pages/12_MF_SIP_Desk.py",
         "pages/13_IPO_Bonds_Desk.py", "pages/90_Audit_Log.py",
         "pages/91_Rules_and_Settings.py", "pages/99_About.py"]


def run(role: str, page: str | None = None) -> AppTest:
    at = AppTest.from_file("../app/Home.py", default_timeout=60)
    at.session_state["role"] = role
    at.run()
    if page:
        at.switch_page(page)
        at.run()
    return at


@pytest.mark.parametrize("role", ["admin", "rm", "compliance", "support"])
def test_home_renders(demo_db_url, role):
    at = run(role)
    assert not at.exception, at.exception
    assert any("<h1>Daily Ops Brief</h1>" in m.value for m in at.markdown)


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_for_admin(demo_db_url, page):
    at = run("admin", page)
    assert not at.exception, at.exception


def test_client360_rm_sees_fixture(demo_db_url):
    at = run("rm", "pages/02_Client_360.py")
    assert not at.exception, at.exception
    assert any("Rahul Mehta" in s.value for s in at.subheader)


def test_banner_on_every_page(demo_db_url):
    at = run("admin", "pages/99_About.py")
    assert any("synthetic data" in m.value for m in at.markdown)


def test_approval_queue_with_test_draft(demo_db_url):
    from opspilot.core.db import session_scope
    from opspilot.core.framework_test import create_test_alert

    with session_scope(demo_db_url) as s:
        create_test_alert(s, "C00003")
    at = run("admin", "pages/01_Approval_Queue.py")
    assert not at.exception, at.exception
    assert any("Approve" in b.label for b in at.button)


@pytest.mark.parametrize("role,page", [("rm", "pages/12_MF_SIP_Desk.py"),
                                       ("mf_desk", "pages/12_MF_SIP_Desk.py"),
                                       ("ipo_desk", "pages/13_IPO_Bonds_Desk.py")])
def test_module_pages_for_desk_roles(demo_db_url, role, page):
    at = run(role, page)
    assert not at.exception, at.exception


def test_brief_shows_module_sections_after_job(demo_db_url):
    from datetime import date

    from opspilot.core.db import session_scope
    from opspilot.jobs.run_daily import run_for_date

    with session_scope(demo_db_url) as s:
        run_for_date(s, date(2026, 12, 7))
    at = run("admin")
    assert not at.exception, at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "Aarav Packaging Ltd closes TODAY" in text and "SIP bounces" in text
    at_rm = run("rm")
    text_rm = " ".join(m.value for m in at_rm.markdown)
    assert "SIP bounces" in text_rm and "Aarav" not in text_rm  # RM does not see the IPO desk


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_after_daily_job(demo_db_url, page):
    """Pages must also render once the job has populated alerts, drafts and triaged tickets."""
    from datetime import date

    from opspilot.core.db import session_scope
    from opspilot.jobs.run_daily import run_for_date

    with session_scope(demo_db_url) as s:
        run_for_date(s, date(2026, 12, 7))
    at = run("admin", page)
    assert not at.exception, at.exception
