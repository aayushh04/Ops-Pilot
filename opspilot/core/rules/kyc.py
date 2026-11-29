"""Onboarding & KYC rules (pure functions).

- PAN format: 5 letters, 4 digits, 1 letter. The 4th letter is the holder type: P = individual
  (C = company, H = HUF, F = firm ...). A retail account application needs a 'P' PAN.
- F&O needs proof of income (exchange requirement for derivatives eligibility).
- Name on PAN must match the name on the bank account (fuzzy match, rapidfuzz
  token_sort_ratio, threshold 85) to prevent third-party bank accounts.
- One PAN = one client: a duplicate PAN means an existing client or misuse.
- Inactive (dormant) accounts: no trade for 12 months -> re-KYC before trading again.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from rapidfuzz import fuzz

from opspilot.core.config import rule
from opspilot.core.formatting import format_inr
from opspilot.core.rules.tax import add_months

DOC_LABELS = {"pan": "PAN card", "address_proof": "address proof", "bank_proof": "bank proof "
              "(cancelled cheque or statement)", "photo": "photograph", "signature": "signature",
              "income_proof": "income proof (needed for F&O)"}


@dataclass(frozen=True)
class Flag:
    code: str
    message: str  # internal wording for the back office
    blocking: bool = True
    client_text: str | None = None  # what the applicant is asked for (None = internal only)


def pan_format_ok(pan: str) -> bool:
    return bool(re.fullmatch(rule("kyc.pan_regex"), pan or ""))


def is_individual_pan(pan: str) -> bool:
    return pan_format_ok(pan) and pan[3] == "P"


def name_match_score(a: str, b: str) -> float:
    return fuzz.token_sort_ratio((a or "").lower(), (b or "").lower())


def check_application(pan: str, name_on_pan: str, name_on_bank: str, docs: dict[str, bool],
                      segments: list[str], existing_pans: set[str]) -> list[Flag]:
    flags: list[Flag] = []
    if not pan_format_ok(pan):
        flags.append(Flag("pan_format", f"PAN '{pan}' is not in the valid format (ABCDE1234F)",
                          client_text="a clear copy of your valid PAN card"))
    elif not is_individual_pan(pan):
        flags.append(Flag("pan_not_individual", "PAN 4th character is not 'P', so it is not an "
                          "individual PAN", client_text="your individual (personal) PAN card"))
    missing = [d for d in rule("kyc.required_docs") if not docs.get(d)]
    for d in missing:
        flags.append(Flag("missing_doc", f"Missing {DOC_LABELS.get(d, d)}",
                          client_text=f"your {DOC_LABELS.get(d, d)}"))
    if rule("kyc.fno_requires_income_proof") and "fno" in segments and not docs.get("income_proof"):
        flags.append(Flag("fno_income_proof", "F&O requested without income proof",
                          client_text="income proof (needed to trade in futures and options)"))
    score = name_match_score(name_on_pan, name_on_bank)
    if score < float(rule("kyc.name_match_threshold")):
        flags.append(Flag("name_mismatch", f"Name on PAN ('{name_on_pan}') does not match the name on "
                          f"the bank account ('{name_on_bank}'); match score {score:.0f}",
                          client_text="bank proof for an account in the same name as on your PAN "
                                      "(the names on your PAN and bank account do not match)"))
    if pan in existing_pans:  # internal only: never tell an applicant about another client
        flags.append(Flag("duplicate_pan", "PAN already belongs to an existing client"))
    return flags


def is_dormant(last_activity: date, today: date) -> bool:
    """No trade for more than `inactive_after_months` months."""
    return today > add_months(last_activity, int(rule("kyc.inactive_after_months")))


def closure_blockers(open_positions: int, ledger_balance: Decimal, holdings: int,
                     has_transfer_instructions: bool = False) -> list[str]:
    out = []
    if open_positions:
        out.append(f"{open_positions} open F&O position(s) must be closed")
    if ledger_balance < 0:
        out.append(f"a debit balance of {format_inr(-ledger_balance)} must be paid")
    if holdings and not has_transfer_instructions:
        out.append(f"{holdings} holding(s) in your demat account need transfer instructions "
                   "(or must be sold)")
    return out
