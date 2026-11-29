"""Drafts and the approval state machine (human in the loop).

    draft --approve--> approved --send--> sent_simulated
    draft --reject (reason required)--> rejected
    draft --edit--> draft (edited=True, grounding re-checked; a failure warns, not blocks)

No client-facing message leaves this module without a human approval, and "sending"
only writes to the `outbox` table: nothing reaches a real phone or inbox.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from opspilot.core import audit
from opspilot.core.ai import grounding, provider, templates
from opspilot.core.clock import sim_now
from opspilot.core.formatting import now_ist
from opspilot.core.models import Alert, Client, Draft, OutboxMessage
from opspilot.core.roles import DemoUser, can_approve

TRANSITIONS: dict[str, set[str]] = {
    "draft": {"approved", "rejected"},
    "approved": {"sent_simulated"},
    "rejected": set(),
    "sent_simulated": set(),
}

# Only drafts from alerts of these severities may be bulk-approved.
BULK_APPROVABLE_SEVERITIES = {"info"}


# Modules can react when a draft is "sent" (e.g. support marks the ticket as replied).
OnSent = Callable[[Session, Alert, Draft], None]
_ON_SENT: dict[str, list[OnSent]] = {}


def register_on_sent(alert_type: str, fn: OnSent) -> None:
    _ON_SENT.setdefault(alert_type, []).append(fn)


class DraftError(Exception):
    """Raised for an invalid transition or a permission failure."""


@dataclass
class EditResult:
    draft: Draft
    grounding_passed: bool
    warning: str | None


def _check_transition(draft: Draft, target: str) -> None:
    if target not in TRANSITIONS.get(draft.status, set()):
        raise DraftError(f"Cannot move draft {draft.draft_id} from '{draft.status}' to '{target}'")


def _client_rm(session: Session, client_id: str | None) -> str | None:
    if not client_id:
        return None
    return session.execute(
        select(Client.rm_id).where(Client.client_id == client_id)
    ).scalar_one_or_none()


def user_can_approve(session: Session, user: DemoUser, draft: Draft) -> bool:
    return can_approve(user, draft.module, _client_rm(session, draft.client_id))


def existing_draft_for_alert(session: Session, alert_id: int) -> Draft | None:
    return session.execute(
        select(Draft).where(Draft.alert_id == alert_id).order_by(Draft.draft_id.desc())
    ).scalars().first()


def create_draft(
    session: Session,
    alert: Alert,
    use_llm: bool | None = None,
    llm_instructions: str | None = None,
) -> Draft:
    """Build a draft from an alert's facts. Idempotent per alert.

    LLM mode (if enabled) is tried first; its text must pass the grounding check or it
    is discarded and the template is used. Every attempt is recorded in generation_log.
    """
    found = existing_draft_for_alert(session, alert.alert_id)
    if found is not None:
        return found

    tpl = templates.render(alert.alert_type, alert.facts)
    body, generator = tpl.body, "template"
    log: list[dict] = []

    want_llm = provider.llm_available() if use_llm is None else use_llm
    if want_llm:
        instructions = llm_instructions or (
            "Rewrite this message so it reads naturally and politely, keeping every fact. "
            f"Channel: {tpl.channel}. Audience: {tpl.audience}.\n\nTEMPLATE:\n{tpl.body}"
        )
        text = provider.generate(session, f"draft:{alert.alert_type}", alert.facts, instructions)
        if text:
            g = grounding.check(text, alert.facts)
            log.append({"generator": "llm", "grounding_passed": g.passed,
                        "issues": [i.model_dump() for i in g.issues]})
            if g.passed:
                body, generator = text, "llm"

    g_final = grounding.check(body, alert.facts)
    log.append({"generator": generator, "grounding_passed": g_final.passed,
                "issues": [i.model_dump() for i in g_final.issues], "final": True})

    draft = Draft(
        alert_id=alert.alert_id,
        client_id=alert.client_id,
        module=alert.module,
        channel=tpl.channel,
        audience=tpl.audience,
        body=body,
        facts=alert.facts,
        generator=generator,
        grounding_passed=g_final.passed,
        grounding_issues=[i.model_dump() for i in g_final.issues],
        generation_log=log,
        status="draft",
        created_at=sim_now(session),
        edited=False,
    )
    session.add(draft)
    session.flush()
    audit.log(session, "draft_created", None, "draft", draft.draft_id,
              after={"alert_id": alert.alert_id, "generator": generator,
                     "grounding_passed": g_final.passed})
    return draft


def edit_draft(session: Session, draft: Draft, new_body: str, user: DemoUser) -> EditResult:
    if draft.status != "draft":
        raise DraftError("Only drafts in 'draft' status can be edited")
    if not user_can_approve(session, user, draft):
        raise DraftError(f"{user.name} cannot edit {draft.module} drafts for this client")
    before = {"body": draft.body, "grounding_passed": draft.grounding_passed}
    g = grounding.check(new_body, draft.facts)
    draft.body = new_body
    draft.edited = True
    draft.grounding_passed = g.passed
    draft.grounding_issues = [i.model_dump() for i in g.issues]
    session.flush()
    audit.log(session, "draft_edited", user, "draft", draft.draft_id, before=before,
              after={"body": new_body, "grounding_passed": g.passed})
    warning = None
    if not g.passed:
        warning = "Grounding check failed after edit: " + "; ".join(
            f"'{i.text}' ({i.reason})" for i in g.issues)
    return EditResult(draft, g.passed, warning)


def approve_draft(session: Session, draft: Draft, user: DemoUser, send: bool = True) -> Draft:
    """Approve (and by default immediately simulate sending) a draft."""
    if not user_can_approve(session, user, draft):
        raise DraftError(f"{user.name} ({user.role_label}) cannot approve {draft.module} drafts"
                         " for this client")
    _check_transition(draft, "approved")
    draft.status = "approved"
    draft.approved_by = user.name
    draft.approved_at = now_ist()
    session.flush()
    audit.log(session, "draft_approved", user, "draft", draft.draft_id,
              before={"status": "draft"}, after={"status": "approved"})
    if draft.alert_id:
        alert = session.get(Alert, draft.alert_id)
        if alert is not None and alert.status == "open":
            alert.status = "actioned"
    if send:
        send_simulated(session, draft, user)
    return draft


def send_simulated(session: Session, draft: Draft, user: DemoUser) -> OutboxMessage:
    """'Send' = write to the outbox table. Never a real SMS/WhatsApp/email."""
    _check_transition(draft, "sent_simulated")
    msg = OutboxMessage(draft_id=draft.draft_id, client_id=draft.client_id,
                        channel=draft.channel, body=draft.body, sent_at=sim_now(session))
    session.add(msg)
    draft.status = "sent_simulated"
    session.flush()
    audit.log(session, "draft_sent_simulated", user, "draft", draft.draft_id,
              before={"status": "approved"},
              after={"status": "sent_simulated", "outbox_message_id": msg.message_id})
    alert = session.get(Alert, draft.alert_id) if draft.alert_id else None
    if alert is not None:
        for fn in _ON_SENT.get(alert.alert_type, []):
            fn(session, alert, draft)
    return msg


def reject_draft(session: Session, draft: Draft, user: DemoUser, reason: str) -> Draft:
    if not reason or not reason.strip():
        raise DraftError("A reason is required to reject a draft")
    if not user_can_approve(session, user, draft):
        raise DraftError(f"{user.name} cannot reject {draft.module} drafts for this client")
    _check_transition(draft, "rejected")
    draft.status = "rejected"
    draft.rejected_reason = reason.strip()
    session.flush()
    audit.log(session, "draft_rejected", user, "draft", draft.draft_id,
              before={"status": "draft"}, after={"status": "rejected", "reason": reason.strip()})
    return draft


def bulk_approvable(session: Session, draft: Draft) -> bool:
    if draft.status != "draft" or not draft.grounding_passed:
        return False
    alert = session.get(Alert, draft.alert_id) if draft.alert_id else None
    return alert is not None and alert.severity in BULK_APPROVABLE_SEVERITIES


def bulk_approve(session: Session, drafts: list[Draft], user: DemoUser) -> tuple[int, list[str]]:
    """Approve many low-risk informational drafts. Others are skipped with a reason."""
    ok, skipped = 0, []
    for d in drafts:
        if not bulk_approvable(session, d):
            skipped.append(f"#{d.draft_id}: not a low-risk informational draft")
            continue
        if not user_can_approve(session, user, d):
            skipped.append(f"#{d.draft_id}: no permission")
            continue
        approve_draft(session, d, user)
        ok += 1
    audit.log(session, "drafts_bulk_approved", user, "draft", None,
              after={"approved": ok, "skipped": len(skipped)})
    return ok, skipped
