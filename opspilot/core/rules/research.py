"""Research distribution rules.

OpsPilot never writes research. It only *reformats* a note written by a (fictional) registered
research analyst into SMS / WhatsApp / email versions, and a hard check blocks distribution if
any version changes, adds or drops a number or the rating. Every version ends with the
configured disclaimer. Only opted-in clients whose risk profile suits the note receive it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from opspilot.core.ai.grounding import check as grounding_check
from opspilot.core.config import rule
from opspilot.core.formatting import format_inr

RATINGS = ("BUY", "ACCUMULATE", "HOLD", "REDUCE", "SELL")


@dataclass(frozen=True)
class NoteFields:
    title: str
    rating: str
    target_price: Decimal
    stop_loss: Decimal
    analyst_name: str
    analyst_reg_no: str

    def facts(self) -> dict[str, Any]:
        return {"title": self.title, "rating": self.rating, "target_price": str(self.target_price),
                "stop_loss": str(self.stop_loss), "analyst_name": self.analyst_name,
                "analyst_reg_no": self.analyst_reg_no}


def disclaimer() -> str:
    return " ".join(str(rule("research.disclaimer")).split())


def build_versions(n: NoteFields) -> dict[str, str]:
    """Template-mode reformatting: only the structured fields are used."""
    tgt, sl, d = format_inr(n.target_price), format_inr(n.stop_loss), disclaimer()
    company = n.title.split(":")[0]
    return {
        "sms": f"{company}: {n.rating}. Target {tgt}, stop-loss {sl}. {d}",
        "whatsapp": (f"*Research update: {company}*\nRating: {n.rating}\nTarget price: {tgt}\n"
                     f"Stop-loss: {sl}\nAnalyst: {n.analyst_name} ({n.analyst_reg_no})\n\n{d}"),
        "email": (f"Subject: {company} — {n.rating}\n\nDear investor,\n\nOur research analyst "
                  f"{n.analyst_name} ({n.analyst_reg_no}) has published a note on {company} with a "
                  f"{n.rating} rating, a target price of {tgt} and a stop-loss of {sl}. Please read "
                  f"the full note before making any decision.\n\n{d}"),
    }


def verify_version(text: str, n: NoteFields) -> list[str]:
    """Hard check. Returns problems; any problem blocks distribution."""
    issues = [f"'{i.text}' is not a number from the note" for i in grounding_check(text, n.facts()).issues]
    found = {r for r in RATINGS if re.search(rf"\b{r}\b", text, re.I)}
    if n.rating not in found:
        issues.append(f"rating {n.rating} is missing")
    issues += [f"different rating '{r}' appears" for r in sorted(found - {n.rating})]
    for label, value in (("target", n.target_price), ("stop-loss", n.stop_loss)):
        if format_inr(value) not in text and str(value) not in text:
            issues.append(f"{label} {format_inr(value)} is missing")
    if not text.strip().endswith(disclaimer()):
        issues.append("disclaimer missing at the end")
    return issues


def eligible(opt_in: bool, risk_profile: str, account_status: str, suitable: list[str]) -> bool:
    return opt_in and account_status == "active" and risk_profile in suitable
