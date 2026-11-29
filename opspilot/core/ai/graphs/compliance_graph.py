"""compliance_graph (LangGraph): injection scan -> extract structured JSON -> validate schema.

Human review happens afterwards on the Compliance Watch page; approving the reviewed
extraction creates tasks. Config is NEVER changed automatically: suggested config keys are
shown for a human to review.

Template mode uses a keyword/regex extractor. LLM mode asks the model for JSON matching the
schema; if that fails validation, the template extraction is used.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from opspilot.core.ai import injection, provider
from opspilot.core.ai.grounding import extract as extract_tokens
from opspilot.core.roles import MODULES, USERS_BY_ROLE

ROLE_NAMES = tuple(USERS_BY_ROLE)


class ActionItem(BaseModel):
    action: str
    owner_role: str
    due_date: date | None = None

    @field_validator("owner_role")
    @classmethod
    def _role(cls, v: str) -> str:
        if v not in ROLE_NAMES:
            raise ValueError(f"unknown role {v}")
        return v


class CircularExtraction(BaseModel):
    title: str
    issuer: str
    date: date
    plain_english_summary: str
    what_changed: list[str] = Field(default_factory=list)
    effective_date: date | None = None
    affected_teams: list[str] = Field(default_factory=list)
    affected_modules: list[str] = Field(default_factory=list)
    action_items: list[ActionItem] = Field(default_factory=list)
    config_keys_possibly_affected: list[str] = Field(default_factory=list)

    @field_validator("affected_modules")
    @classmethod
    def _mods(cls, v: list[str]) -> list[str]:
        bad = [m for m in v if m not in MODULES]
        if bad:
            raise ValueError(f"unknown modules {bad}")
        return v


# keyword -> (team, module, owner role, config keys)
TOPICS = [
    (("lot size", "lot", "derivative", "margin", "peak margin", "f&o"), "RMS", "M2", "rms",
     ["market.nifty_lot_size", "margin.penalty", "margin.snapshots_per_day"]),
    (("public issue", "ipo", "upi mandate"), "IPO desk", "M4", "ipo_desk",
     ["ipo.upi_mandate_cutoff_time"]),
    (("sip", "mutual fund", "asset management"), "MF desk", "M3", "mf_desk",
     ["sip.consecutive_failures_to_cancel"]),
    (("contract note",), "Back office", "M7", "back_office", ["back_office.contract_note_max_hours"]),
    (("running account", "settle client funds", "settlement"), "Back office", "M7", "back_office", []),
    (("inactive", "re-kyc", "dormant"), "Onboarding & KYC", "M1", "back_office",
     ["kyc.inactive_after_months"]),
    (("pledge",), "RMS", "M2", "rms", ["margin.cash_component_min_pct"]),
    (("statement",), "Back office", "M7", "back_office", []),
    (("trading hours", "session"), "RMS", "M2", "rms", []),
]


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.])\s+", re.sub(r"\s+", " ", text)) if s.strip()]


def _dates_in(sentence: str) -> list[date]:
    out = []
    for _, pd in extract_tokens(sentence).dates:
        if pd.day and pd.year:
            out.append(date(pd.year, pd.month, pd.day))
    return out


def template_extract(title: str, issuer: str, d: date, text: str) -> dict[str, Any]:
    body = text.split("Subject:", 1)[-1]
    sents = [s for s in _sentences(body) if "SAMPLE CIRCULAR" not in s]
    subject = sents[0] if sents else title
    content = sents[1:] or sents
    low = text.lower()
    teams, mods, roles, keys = [], [], [], []
    for kws, team, mod, role, cfg in TOPICS:
        if any(k in low for k in kws):
            for lst, v in ((teams, team), (mods, mod), (roles, role)):
                if v not in lst:
                    lst.append(v)
            keys += [k for k in cfg if k not in keys]
    owner = roles[0] if roles else "compliance"
    changed = [s for s in content if re.search(r"\b(will|revised|shall|continue|changed?)\b", s, re.I)]
    eff = None
    for s in content:
        if re.search(r"with effect from|effective", s, re.I):
            ds = _dates_in(s)
            eff = ds[0] if ds else None
            break
    actions = []
    for s in content:
        if re.search(r"\b(must|should|shall|advised|reminded|encouraged)\b", s, re.I):
            m = re.search(r"\bby (\d{1,2} \w+ \d{4})", s)
            due = _dates_in(m.group(1))[0] if m and _dates_in(m.group(1)) else None
            actions.append({"action": s, "owner_role": owner, "due_date": due})
    deadline = next((a["due_date"] for a in actions if a["due_date"]), None) or d + timedelta(days=10)
    for a in actions:
        a["due_date"] = a["due_date"] or deadline
    return {"title": title, "issuer": issuer, "date": d,
            "plain_english_summary": " ".join(content[:2]) if content else subject,
            "what_changed": changed, "effective_date": eff, "affected_teams": teams,
            "affected_modules": mods, "action_items": actions,
            "config_keys_possibly_affected": keys}


class ComplianceState(TypedDict, total=False):
    title: str
    issuer: str
    date: date
    text: str
    injection_flagged: bool
    injection_reasons: list[str]
    raw: dict[str, Any]
    extraction: dict[str, Any]
    errors: list[str]
    generator: str


def build_graph(session: Session | None = None):  # noqa: ANN201
    use_llm = provider.llm_available() and session is not None

    def scan(s: ComplianceState) -> ComplianceState:
        res = injection.detect(s["text"])
        return {"injection_flagged": res.flagged, "injection_reasons": res.reasons}

    def extract(s: ComplianceState) -> ComplianceState:
        raw = template_extract(s["title"], s["issuer"], s["date"], s["text"])
        gen = "template"
        if use_llm:
            schema = json.dumps(CircularExtraction.model_json_schema())
            ans = provider.generate(session, "circular_extract", {"title": s["title"]},
                                    "Extract the circular into JSON matching this schema. Reply "
                                    f"with JSON only.\nSCHEMA: {schema}\n"
                                    + injection.wrap_untrusted(s["text"], "circular"))
            try:
                CircularExtraction.model_validate_json(ans or "")
                raw, gen = json.loads(ans), "llm"
            except (ValidationError, ValueError, TypeError):
                pass
        return {"raw": raw, "generator": gen}

    def validate(s: ComplianceState) -> ComplianceState:
        try:
            ok = CircularExtraction.model_validate(s["raw"])
            return {"extraction": json.loads(ok.model_dump_json()), "errors": []}
        except ValidationError as e:
            return {"extraction": s["raw"], "errors": [str(x["msg"]) for x in e.errors()]}

    g = StateGraph(ComplianceState)
    g.add_node("injection_scan", scan)
    g.add_node("extract", extract)
    g.add_node("validate", validate)
    g.add_edge(START, "injection_scan")
    g.add_edge("injection_scan", "extract")
    g.add_edge("extract", "validate")
    g.add_edge("validate", END)
    return g.compile()


def run(title: str, issuer: str, d: date, text: str, session: Session | None = None) -> ComplianceState:
    return build_graph(session).invoke({"title": title, "issuer": issuer, "date": d, "text": text})
