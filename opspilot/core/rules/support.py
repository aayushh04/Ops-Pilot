"""Support rules: keyword classifier (template mode), SLA maths, KB retrieval.

SLA: every ticket category has a target response time (rules.yaml support.sla_hours).
due = received + SLA hours. With less than 20% of the window left the ticket is "near
breach" (warning); past the due time it is "breached" (high).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from opspilot.core.config import rule

LABELS = ("payout_status", "fund_addition", "contract_note", "kyc_change", "charges_query",
          "pledge_unpledge", "ipo_status", "sip_query", "technical_login", "complaint", "other")

# keyword -> weight, per label. Multi-word phrases are matched as phrases.
KEYWORDS: dict[str, dict[str, int]] = {
    "payout_status": {"payout": 3, "withdraw": 3, "withdrawal": 3, "not credited": 1},
    "fund_addition": {"add funds": 3, "added money": 3, "add money": 3, "net banking": 2,
                      "transferred": 2, "not reflecting": 2, "upi": 1, "balance": 1, "paid via": 2},
    "contract_note": {"contract note": 3},  # plurals match automatically
    "kyc_change": {"address": 3, "email": 3, "nominee": 3, "mobile number": 3, "kyc": 2,
                   "update my": 1},
    "charges_query": {"charge": 3, "charged": 3, "brokerage": 3, "gst": 2, "stt": 2},
    "pledge_unpledge": {"pledge": 4, "unpledge": 4},
    "ipo_status": {"ipo": 4, "allotment": 3},
    "sip_query": {"sip": 4},
    "technical_login": {"login": 3, "log in": 3, "logging in": 3, "otp": 2, "password": 3,
                        "crash": 3, "crashing": 3, "locked": 2, "app": 1},
    "complaint": {"complaint": 5, "grievance": 5, "escalate": 4, "scores": 4, "unhappy": 3},
}


def classify(text: str) -> tuple[str, dict[str, int]]:
    """Score each label by weighted keyword hits; the highest wins, 'other' if none."""
    t = " " + re.sub(r"[^a-z0-9 ]", " ", (text or "").lower()) + " "
    scores = {}
    for label, kws in KEYWORDS.items():
        s = sum(w for kw, w in kws.items() if f" {kw} " in t or f" {kw}s " in t)
        if s:
            scores[label] = s
    if not scores:
        return "other", {}
    return max(scores, key=lambda k: (scores[k], -LABELS.index(k))), scores


def sla_hours(category: str) -> int:
    hours = rule("support.sla_hours")
    return int(hours.get(category, hours["other"]))


def sla_due(received_at: datetime, category: str) -> datetime:
    return received_at + timedelta(hours=sla_hours(category))


def sla_status(now: datetime, received_at: datetime, due_at: datetime) -> str:
    """ok | near_breach | breached"""
    if now > due_at:
        return "breached"
    total = (due_at - received_at).total_seconds()
    left = (due_at - now).total_seconds()
    if total > 0 and left / total * 100 < float(rule("support.near_breach_pct_time_left")):
        return "near_breach"
    return "ok"


@dataclass(frozen=True)
class KbHit:
    doc_id: str
    title: str
    snippet: str
    score: int


def retrieve(query: str, category: str, docs: list[tuple[str, str, str, list[str]]], k: int = 2
             ) -> list[KbHit]:
    """Keyword retrieval over KB docs (doc_id, title, body, tags): tag match on the predicted
    category counts most, then word overlap with the ticket."""
    words = set(re.findall(r"[a-z]{4,}", query.lower()))
    hits = []
    for doc_id, title, body, tags in docs:
        score = 10 if category in tags else 0
        score += len(words & set(re.findall(r"[a-z]{4,}", (title + " " + body).lower())))
        if score:
            plain = body.split("\n", 2)[-1].strip().lstrip("*").strip()
            first = re.split(r"(?<=\.)\s", plain)
            hits.append(KbHit(doc_id, title, " ".join(first[:2]), score))
    return sorted(hits, key=lambda h: -h.score)[:k]
