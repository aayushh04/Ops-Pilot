"""Phase 0 acceptance: test alert -> draft -> approve -> outbox -> audit."""

import pytest
from sqlalchemy import func, select

from opspilot.core import drafts as dr
from opspilot.core.alerts import raise_alerts
from opspilot.core.framework_test import create_test_alert
from opspilot.core.models import Alert, AuditLog, Draft, OutboxMessage
from opspilot.core.roles import get_user
from opspilot.core.schemas import AlertIn


def audit_actions(session, entity_id):
    return [r.action for r in session.execute(
        select(AuditLog).where(AuditLog.entity_type == "draft",
                               AuditLog.entity_id == str(entity_id)).order_by(AuditLog.id)
    ).scalars()]


def test_full_flow(session):
    alert, draft = create_test_alert(session, "C00001")
    assert draft.status == "draft"
    assert draft.generator == "template"
    assert draft.grounding_passed, draft.grounding_issues
    assert "Rahul" in draft.body

    admin = get_user("admin")
    dr.approve_draft(session, draft, admin)
    assert draft.status == "sent_simulated"
    assert draft.approved_by == "Admin Demo"
    out = session.execute(select(OutboxMessage).where(OutboxMessage.draft_id == draft.draft_id)
                          ).scalar_one()
    assert out.body == draft.body and out.client_id == "C00001"
    assert session.get(Alert, alert.alert_id).status == "actioned"
    assert audit_actions(session, draft.draft_id) == [
        "draft_created", "draft_approved", "draft_sent_simulated"]


def test_alerts_are_deduplicated(session):
    a = AlertIn(module="SYS", alert_type="framework_test", severity="info", entity_type="client",
                entity_id="C00002", client_id="C00002", title="x",
                facts={"client_name": "Priya Nair", "as_of": "2026-12-07", "ledger_balance": "1"})
    from datetime import date
    new1, _ = raise_alerts(session, [a, a], date(2026, 12, 7))
    new2, existing = raise_alerts(session, [a], date(2026, 12, 7))
    assert len(new1) == 1 and not new2 and len(existing) == 1


def test_create_draft_is_idempotent(session):
    alert, d1 = create_test_alert(session, "C00004")
    d2 = dr.create_draft(session, alert)
    assert d1.draft_id == d2.draft_id


def test_permissions(session):
    _, draft = create_test_alert(session, "C00001")
    # SYS drafts: only admin
    with pytest.raises(dr.DraftError):
        dr.approve_draft(session, draft, get_user("mf_desk"))
    assert draft.status == "draft"


def test_rm_only_own_clients(session):
    rm = get_user("rm")
    draft = Draft(module="M3", client_id="C00001", channel="whatsapp", audience="client",
                  body="x", facts={}, generator="template", grounding_passed=True,
                  status="draft", created_at=__import__("datetime").datetime.now())
    other = Draft(module="M3", client_id=None, channel="whatsapp", audience="client", body="x",
                  facts={}, generator="template", grounding_passed=True, status="draft",
                  created_at=draft.created_at)
    session.add_all([draft, other])
    session.flush()
    assert dr.user_can_approve(session, rm, draft)  # C00001 belongs to RM Sharma
    assert not dr.user_can_approve(session, rm, other)
    assert not dr.user_can_approve(session, get_user("ipo_desk"), draft)
    assert dr.user_can_approve(session, get_user("mf_desk"), draft)


def test_reject_requires_reason(session):
    _, draft = create_test_alert(session, "C00005")
    admin = get_user("admin")
    with pytest.raises(dr.DraftError):
        dr.reject_draft(session, draft, admin, "  ")
    dr.reject_draft(session, draft, admin, "Wrong client")
    assert draft.status == "rejected" and draft.rejected_reason == "Wrong client"
    with pytest.raises(dr.DraftError):
        dr.approve_draft(session, draft, admin)  # rejected is terminal


def test_edit_reruns_grounding_and_warns(session):
    _, draft = create_test_alert(session, "C00008")
    admin = get_user("admin")
    res = dr.edit_draft(session, draft, draft.body + " Bonus ₹99,999 credited!", admin)
    assert draft.edited and draft.status == "draft"
    assert not res.grounding_passed and "99,999" in res.warning
    res2 = dr.edit_draft(session, draft, "Hi Meera, no action is needed.", admin)
    assert res2.grounding_passed and res2.warning is None


def test_bulk_approve_only_info(session):
    _, d_info = create_test_alert(session, "C00006")
    alert_high = Alert(module="SYS", alert_type="framework_test", severity="high",
                       entity_type="client", entity_id="X", client_id="C00007", title="t",
                       facts={}, created_for_date=__import__("datetime").date(2026, 12, 7))
    session.add(alert_high)
    session.flush()
    d_high = Draft(alert_id=alert_high.alert_id, module="SYS", client_id="C00007",
                   channel="whatsapp", audience="client", body="x", facts={},
                   generator="template", grounding_passed=True, status="draft",
                   created_at=d_info.created_at)
    session.add(d_high)
    session.flush()
    ok, skipped = dr.bulk_approve(session, [d_info, d_high], get_user("admin"))
    assert ok == 1 and len(skipped) == 1
    assert d_high.status == "draft"


def test_outbox_only_via_approval(session):
    before = session.execute(select(func.count()).select_from(OutboxMessage)).scalar_one()
    create_test_alert(session, "C00009")
    after = session.execute(select(func.count()).select_from(OutboxMessage)).scalar_one()
    assert before == after
