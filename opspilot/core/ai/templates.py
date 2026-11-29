"""Template-mode drafts: one plain-English template per alert type.

Templates are the source of truth for what a message must contain. LLM mode may
improve the wording but must carry the same facts (and must pass the grounding check).
Each module registers its templates with `@template("<alert_type>")`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from opspilot.core.formatting import format_day_month, format_inr

TemplateFn = Callable[[dict[str, Any]], "TemplateOut"]
_REGISTRY: dict[str, TemplateFn] = {}


@dataclass(frozen=True)
class TemplateOut:
    body: str
    channel: str = "whatsapp"  # whatsapp|sms|email|internal
    audience: str = "client"  # client|internal


def template(alert_type: str) -> Callable[[TemplateFn], TemplateFn]:
    def deco(fn: TemplateFn) -> TemplateFn:
        _REGISTRY[alert_type] = fn
        return fn

    return deco


def has_template(alert_type: str) -> bool:
    return alert_type in _REGISTRY


def render(alert_type: str, facts: dict[str, Any]) -> TemplateOut:
    if alert_type not in _REGISTRY:
        raise KeyError(f"No template registered for alert type '{alert_type}'")
    return _REGISTRY[alert_type](facts)


def registered() -> list[str]:
    return sorted(_REGISTRY)


# ---------------------------------------------------------------------------
# Small helpers so templates read naturally
# ---------------------------------------------------------------------------

def first_name(full: str) -> str:
    return (full or "").split()[0] if full else "there"


def inr(v: Any) -> str:
    return format_inr(v)


def day_month(v: str | date) -> str:
    d = date.fromisoformat(v) if isinstance(v, str) else v
    return format_day_month(d)


# ---------------------------------------------------------------------------
# Framework test template (Phase 0): exercises alert -> draft -> approve -> outbox
# ---------------------------------------------------------------------------

@template("framework_test")
def _framework_test(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        body=(
            f"Hi {first_name(f['client_name'])}, this is a test message from OpsPilot. "
            f"Your ledger balance on {day_month(f['as_of'])} is {inr(f['ledger_balance'])}. "
            "No action is needed."
        ),
        channel="whatsapp",
        audience="client",
    )


# ---------------------------------------------------------------------------
# M3 MF & SIP Desk
# ---------------------------------------------------------------------------

def _reason(f: dict[str, Any]) -> str:
    from opspilot.core.rules.mf_sip import REASON_TEXT  # noqa: PLC0415

    return REASON_TEXT.get(f.get("failure_reason") or "", "")


@template("sip_bounce_warning")
def _sip_bounce_warning(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, your SIP of {inr(f['amount'])} in {f['scheme']} "
        f"couldn't be debited on {day_month(f['failed_on'])} {_reason(f)}. Please keep "
        f"{inr(f['amount'])} in your account before {day_month(f['next_due'])} so the next "
        "instalment goes through. Reply here if you'd like to change the amount or date."
    )


@template("sip_bounce_high")
def _sip_bounce_high(f: dict[str, Any]) -> TemplateOut:
    from opspilot.core.rules.mf_sip import ORDINAL  # noqa: PLC0415

    nxt = date.fromisoformat(f["next_due"])
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, your SIP of {inr(f['amount'])} in {f['scheme']} "
        f"couldn't be debited on {day_month(f['failed_on'])} {_reason(f)}. This is the "
        f"{ORDINAL.get(int(f['consecutive_failures']), 'latest')} missed instalment in a row. "
        f"If the {nxt.strftime('%B')} debit also fails, the SIP will be cancelled. Please keep "
        f"{inr(f['amount'])} in your account before {day_month(nxt)}. Reply here if you'd like "
        "to change the amount or date."
    )


@template("sip_first_debit_failed")
def _sip_first_debit_failed(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, the first instalment of your new SIP of "
        f"{inr(f['amount'])} in {f['scheme']} couldn't be debited on {day_month(f['failed_on'])}. "
        "This usually means the bank auto-debit mandate isn't approved yet. Please approve it in "
        f"your bank's app or net banking before {day_month(f['next_due'])} so the next "
        "instalment goes through. Reply here if you need help."
    )


@template("sip_cancelled")
def _sip_cancelled(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, your SIP of {inr(f['amount'])} in {f['scheme']} "
        f"has been stopped by the fund house after {f['consecutive_failures']} missed "
        f"instalments in a row (the last one on {day_month(f['failed_on'])}). The money you have "
        "already invested stays invested. If you'd like to restart the SIP, reply here and "
        f"{f['rm_name']} will help you set it up again."
    )


@template("sip_ending_soon")
def _sip_ending_soon(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, your SIP of {inr(f['amount'])} in {f['scheme']} is "
        f"scheduled to end on {day_month(f['end_date'])}. If you'd like to keep investing, reply "
        "here and we'll help you renew it."
    )


@template("tax_harvest_note")
def _tax_harvest_note(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        f"Internal note for {f['rm_name']} (not for the client). {f['client_name']} "
        f"({f['client_id']}) has booked {inr(f['realised_ltcg'])} of long-term equity gains in "
        f"tax year {f['tax_year']}. The yearly LTCG exemption is {inr(f['exemption'])}, leaving "
        f"{inr(f['headroom'])} of headroom. Unrealised long-term equity fund gains are "
        f"{inr(f['unrealised_lt_gain'])}, so up to {inr(f['harvestable'])} could be realised "
        f"without LTCG tax before {day_month(f['tax_year_end'])} "
        f"{date.fromisoformat(f['tax_year_end']).year}. Indicative calculation only, not tax "
        "advice; discuss with the client before any action.",
        channel="internal", audience="internal",
    )


# ---------------------------------------------------------------------------
# M4 IPO Desk
# ---------------------------------------------------------------------------

@template("ipo_upi_pending")
def _ipo_upi_pending(f: dict[str, Any]) -> TemplateOut:
    lots = int(f["lots"])
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, your application for {lots} lot{'s' if lots > 1 else ''} "
        f"of {f['company']} ({inr(f['amount'])}) is waiting for your UPI approval. The issue "
        f"closes today, {day_month(f['close_date'])}. Please approve the mandate in your UPI app "
        f"before {_time12(f['cutoff_time'])}, or the application will be rejected."
    )


@template("ipo_allotted")
def _ipo_allotted(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, you have been allotted {f['allotted_shares']} "
        f"shares of {f['company']} at {inr(f['issue_price'])} per share "
        f"({inr(f['amount_debited'])} in total). The shares will be credited to your demat "
        f"account by {day_month(f['credit_date'])}, and listing is expected on "
        f"{day_month(f['listing_date'])}."
    )


@template("ipo_not_allotted")
def _ipo_not_allotted(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, your application for {f['company']} did not get an "
        "allotment this time; allotment is decided by the registrar. The blocked amount of "
        f"{inr(f['amount'])} will be released in your bank account by {day_month(f['unblock_by'])}."
    )


@template("ipo_rejected")
def _ipo_rejected(f: dict[str, Any]) -> TemplateOut:
    from opspilot.core.rules.ipo import REJECTION_TEXT  # noqa: PLC0415

    why = REJECTION_TEXT.get(f["reason"], "it did not meet the issue's requirements")
    if f["reason"] == "mandate_not_accepted":
        why = (f"the UPI mandate was not approved before {_time12(f['cutoff_time'])} on the "
               f"closing day, {day_month(f['close_date'])}")
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, your application for {f['company']} was not "
        f"accepted because {why}. Reply here if you'd like help with your next IPO application."
    )


@template("ipo_unblock_pending")
def _ipo_unblock_pending(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, the {inr(f['amount'])} blocked for your "
        f"{f['company']} application should have been released by {day_month(f['unblock_by'])}. "
        "We are following up with the registrar and your bank and will update you. Sorry for "
        "the delay."
    )


def _time12(hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    suffix = "am" if h < 12 else "pm"
    h12 = h % 12 or 12
    return f"{h12} {suffix}" if m == 0 else f"{h12}:{m:02d} {suffix}"


# ---------------------------------------------------------------------------
# M2 RMS
# ---------------------------------------------------------------------------

@template("margin_shortfall")
def _margin_shortfall(f: dict[str, Any]) -> TemplateOut:
    if f.get("exempt"):
        risk = ("No exchange penalty applies today because of the large market move, but one "
                "will apply if the shortfall continues.")
    else:
        risk = (f"If it is not covered, the exchange levies a penalty (estimated "
                f"{inr(f['penalty_total'])} including GST for today) and positions may be "
                "squared off.")
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, your F&O account is short of margin by "
        f"{inr(f['shortfall'])} today: the required margin is {inr(f['required'])} and your usable "
        f"margin is {inr(f['usable'])}. Please add {inr(f['shortfall'])} or reduce your position "
        f"today. {risk}"
    )


@template("stock_future_expiry")
def _stock_future_expiry(f: dict[str, Any]) -> TemplateOut:
    lots = int(f["lots"])
    qty = format_number(f["quantity"])
    if f["direction"] == "long":
        what = (f"you would need to pay the full contract value of about {inr(f['contract_value'])} "
                f"and take delivery of {qty} shares")
    else:
        what = f"you would need to deliver {qty} shares from your demat account"
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, your position of {lots} lot{'s' if lots > 1 else ''} "
        f"in {f['instrument']} expires on {day_month(f['expiry_date'])}. Stock futures held to "
        f"expiry are physically settled: {what}. If you don't want this, please close or roll "
        "over the position before expiry."
    )


@template("mtm_loss_urgent")
def _mtm_loss_urgent(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        f"Internal (RMS): {f['client_name']} ({f['client_id']}) has an MTM loss of "
        f"{inr(f['mtm_loss'])} today, which is {f['loss_pct']}% of usable margin of "
        f"{inr(f['usable'])}. Review the position and contact the client before considering a "
        "square-off.", channel="internal", audience="internal")


# ---------------------------------------------------------------------------
# M7 Back office
# ---------------------------------------------------------------------------

@template("payout_delayed")
def _payout_delayed(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, your withdrawal of {inr(f['amount'])} requested on "
        f"{day_month(f['requested_on'])} is taking longer than usual. Our team is checking it and "
        "will update you shortly. Sorry for the delay."
    )


def format_number(v: Any) -> str:
    from opspilot.core.formatting import format_number_indian  # noqa: PLC0415

    return format_number_indian(v)


# ---------------------------------------------------------------------------
# M6 Support
# ---------------------------------------------------------------------------

IPO_STATUS_TEXT = {
    "submitted": "submitted, waiting for your UPI mandate approval",
    "valid": "valid (your UPI mandate is approved); allotment is decided after the issue closes",
    "allotted": "allotted",
    "not_allotted": "not allotted this time; the blocked amount is released after allotment",
    "rejected": "rejected",
}


def _ticket_reply(f: dict[str, Any]) -> TemplateOut:
    cat = f.get("category")
    body = None
    if cat == "payout_status" and f.get("payout_amount"):
        amt, req = inr(f["payout_amount"]), day_month(f["payout_requested_on"])
        if f["payout_status"] == "processed":
            body = (f"your withdrawal of {amt} requested on {req} was processed on "
                    f"{day_month(f['payout_processed_on'])} and sent to your registered bank "
                    f"account (bank reference {f['payout_utr']}). Bank credits usually reflect "
                    "within a few hours.")
        elif f["payout_status"] == "requested":
            body = (f"your withdrawal of {amt} requested on {req} is being processed and will be "
                    "sent to your registered bank account. We will update you once it is done.")
        else:
            body = (f"your withdrawal of {amt} requested on {req} could not be processed. Our "
                    "team will contact you to resolve it.")
    elif cat == "fund_addition" and f.get("last_payin_amount"):
        body = (f"the latest funds we received in your account were {inr(f['last_payin_amount'])} "
                f"on {day_month(f['last_payin_date'])}. If you transferred money after that, "
                "please share the bank reference so we can trace it.")
    elif cat == "contract_note" and f.get("last_trade_date"):
        body = (f"the contract note for your trades on {day_month(f['last_trade_date'])} "
                + ("was emailed to your registered email address. Please check your spam folder; "
                   "we can resend it if needed." if f.get("note_sent")
                   else "is being sent to your registered email address today."))
    elif cat == "ipo_status" and f.get("ipo_company"):
        body = (f"your application for {f['ipo_company']} is currently "
                f"{IPO_STATUS_TEXT.get(f['ipo_status'], f['ipo_status'])}.")
    elif cat == "sip_query" and f.get("sip_scheme"):
        ok = f.get("sip_last_debit_status") == "success"
        body = (f"for your SIP of {inr(f['sip_amount'])} in {f['sip_scheme']}, the last instalment "
                f"on {day_month(f['sip_last_debit_date'])} "
                + ("went through successfully." if ok else "could not be debited. Please keep "
                   "the amount in your bank account before the next debit date."))
    elif cat == "complaint" and f.get("complaint_id"):
        body = (f"we have registered your complaint (reference {f['complaint_id']}) and escalated "
                "it to our grievance team. You will receive a response by "
                f"{day_month(f['complaint_due'])}.")
    if body is None:
        body = (f.get("kb_snippet") or "thank you for your message.") + \
            " A member of our team will follow up if you need anything more."
    src = f" (Source: {f['kb_title']}.)" if f.get("kb_title") else ""
    return TemplateOut(f"Hi {first_name(f['client_name'])}, {body}{src} Reply here if you need "
                       "anything else.")


template("ticket_reply")(_ticket_reply)
template("ticket_complaint")(_ticket_reply)


# ---------------------------------------------------------------------------
# M1 KYC, M8 Partners, M10 Renewals
# ---------------------------------------------------------------------------

@template("kyc_flagged")
def _kyc_flagged(f: dict[str, Any]) -> TemplateOut:
    items = "; ".join(f["issues"]) if f["issues"] else "a few details need verification"
    return TemplateOut(
        f"Dear {f['applicant_name']}, thank you for applying to open an account with us "
        f"(application {f['app_id']}). Before we can open it, we need the following: {items}. "
        "Please upload the documents in the onboarding portal or reply to this email.",
        channel="email")


@template("client_dormant")
def _client_dormant(f: dict[str, Any]) -> TemplateOut:
    last = date.fromisoformat(f["last_trade"])
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, your trading account has had no trades since "
        f"{day_month(last)} {last.year}, so it has been marked inactive as required by exchange "
        "rules. Your holdings remain safe in your demat account. To trade again, please complete a "
        "quick re-KYC by confirming your details; reply here and we will send you the link.")


@template("closure_blocked")
def _closure_blocked(f: dict[str, Any]) -> TemplateOut:
    return TemplateOut(
        f"Hi {first_name(f['client_name'])}, we have received your request to close your account "
        f"(reference {f['request_id']}). Before we can close it: " + "; ".join(f["blockers"])
        + ". Reply here if you need help with any of these.", channel="email")


@template("partner_falling_activity")
def _partner_falling(f: dict[str, Any]) -> TemplateOut:
    m = date.fromisoformat(f["month"])
    return TemplateOut(
        f"Internal (partner desk): {f['partner_name']} ({f['partner_id']}) generated "
        f"{inr(f['last_month_brokerage'])} of brokerage in {m:%B} {m.year}, well below its recent "
        f"average. {f['inactive_clients']} of its {f['clients']} clients have had no trade or SIP "
        "recently. Suggest a review call and a win-back list for the partner.",
        channel="internal", audience="internal")


@template("renewal_reminder")
def _renewal_reminder(f: dict[str, Any]) -> TemplateOut:
    name, due = first_name(f["client_name"]), day_month(f["due_date"])
    kind = f["product_type"]
    if kind in ("fd", "ncd"):
        label = "corporate FD" if kind == "fd" else "NCD"
        body = (f"your {label} of {inr(f['amount'])} with {f['provider']} matures on {due}. Reply "
                "here if you'd like to renew it or have the amount paid out to your bank account.")
    elif kind == "insurance":
        body = (f"your insurance premium of {inr(f['amount'])} with {f['provider']} is due for "
                f"renewal on {due}. Please pay it before the due date to keep your cover active.")
    else:
        body = (f"your NPS Tier I account needs a minimum contribution of {inr(f['nps_minimum'])} "
                f"in this financial year, which ends on {due}, to stay active. Contributions so far: "
                f"{inr(f['amount'])}.")
    return TemplateOut(f"Hi {name}, {body}")
