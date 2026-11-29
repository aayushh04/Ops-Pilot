"""support_graph (LangGraph): classify -> injection check -> retrieve -> draft -> grounding.

Template mode (default) runs every node deterministically. In LLM mode the classify node asks
the model for a label from the fixed set (falling back to keywords if the answer is not a
valid label) and a classifier step double-checks injection; drafting still goes through the
template + grounding check in drafts.create_draft.

Flagged (suspicious) tickets stop after the injection node: no reply is drafted.
"""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from opspilot.core.ai import grounding, injection, provider, templates
from opspilot.core.rules import support as rules


class SupportState(TypedDict, total=False):
    text: str
    client_facts: dict[str, Any]
    facts_fn: Any  # optional callable(category) -> dict of client facts for that category
    kb_docs: list[tuple[str, str, str, list[str]]]
    category: str
    scores: dict[str, int]
    injection_flagged: bool
    injection_reasons: list[str]
    kb_hits: list[dict[str, Any]]
    facts: dict[str, Any]
    draft: str
    grounding_passed: bool
    route: str


def build_graph(session: Session | None = None):  # noqa: ANN201
    use_llm = provider.llm_available() and session is not None

    def classify(s: SupportState) -> SupportState:
        cat, scores = rules.classify(s["text"])
        if use_llm:
            ans = provider.generate(
                session, "support_classify", {"labels": list(rules.LABELS)},
                "Classify the support ticket into exactly one label from the list. Reply with "
                "the label only.\n" + injection.wrap_untrusted(s["text"], "ticket"))
            if ans and ans.strip() in rules.LABELS:
                cat = ans.strip()
        return {"category": cat, "scores": scores}

    def check_injection(s: SupportState) -> SupportState:
        res = injection.detect(s["text"])
        reasons = list(res.reasons)
        if use_llm and not res.flagged:
            ans = provider.generate(
                session, "support_injection", {"labels": list(injection.CLASSIFIER_LABELS)},
                "Label this client message with one of the labels only.\n"
                + injection.wrap_untrusted(s["text"], "ticket"))
            if ans and ans.strip() in injection.CLASSIFIER_LABELS[1:]:
                reasons.append(f"LLM classifier: {ans.strip()}")
        return {"injection_flagged": bool(reasons), "injection_reasons": reasons,
                "route": "escalate" if reasons else "continue"}

    def retrieve(s: SupportState) -> SupportState:
        hits = rules.retrieve(s["text"], s["category"], s.get("kb_docs", []))
        out: SupportState = {"kb_hits": [h.__dict__ for h in hits]}
        if s.get("facts_fn"):
            out["client_facts"] = dict(s.get("client_facts", {})) | s["facts_fn"](s["category"])
        return out

    def draft(s: SupportState) -> SupportState:
        top = s["kb_hits"][0] if s.get("kb_hits") else None
        facts = dict(s.get("client_facts", {})) | {
            "category": s["category"],
            "kb_title": top["title"] if top else None,
            "kb_snippet": top["snippet"] if top else None,
        }
        return {"facts": facts, "draft": templates.render("ticket_reply", facts).body}

    def ground(s: SupportState) -> SupportState:
        return {"grounding_passed": grounding.check(s["draft"], s["facts"]).passed}

    g = StateGraph(SupportState)
    g.add_node("classify", classify)
    g.add_node("injection_check", check_injection)
    g.add_node("retrieve", retrieve)
    g.add_node("draft", draft)
    g.add_node("grounding", ground)
    g.add_edge(START, "classify")
    g.add_edge("classify", "injection_check")
    g.add_conditional_edges("injection_check", lambda s: s["route"],
                            {"escalate": END, "continue": "retrieve"})
    g.add_edge("retrieve", "draft")
    g.add_edge("draft", "grounding")
    g.add_edge("grounding", END)
    return g.compile()


def run(text: str, client_facts: dict[str, Any], kb_docs: list, session: Session | None = None,
        facts_fn: Any = None) -> SupportState:
    state: SupportState = {"text": text, "client_facts": client_facts, "kb_docs": kb_docs}
    if facts_fn is not None:
        state["facts_fn"] = facts_fn
    return build_graph(session).invoke(state)
