"""Grounding check: every number, amount, date and time in a draft must come from its facts.

Principle 3: "rules do the maths, AI writes the words". An LLM can phrase a message
nicely but may invent or mis-copy a number (₹4,500 becomes ₹45,000). Before a draft can
reach the approval queue we extract every numeric token from it and demand that each
one matches a value in the facts the draft was built from. If anything does not match,
the LLM draft is thrown away and the deterministic template is used instead.

Recognised formats
- Amounts:  ₹1,85,000 · Rs. 1,85,000 · INR 185000 · 185000 · ₹22.50 · 1.85 lakh · ₹1.5 crore
- Percent:  2.43% · 0.5 %
- Dates:    7 Dec · 7 December 2026 · Dec 7, 2026 · 07-12-2026 · 07/12/2026 · 2026-12-07
            · January 2027 (month + year)
- Times:    17:00 · 5 pm · 5:00 pm
- Codes:    tokens mixing letters and digits (C00001, 29DEC2026) must appear verbatim
- Ordinals: 2nd, 5th are treated as the numbers 2 and 5

Limitations (documented, tested): number *words* ("two", "second") are not checked.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from opspilot.core.schemas import GroundingIssue, GroundingResult

MONTHS = {
    m: i + 1
    for i, names in enumerate(
        [
            ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
            ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
            ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
            ("dec", "december"),
        ]
    )
    for m in names
}
_MON = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"

# Order matters: dates/times are removed from the text before numbers are scanned.
RE_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})(?:[T ][\d:.+]+)?\b")
RE_DMY_NUM = re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b")
RE_D_MON_Y = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MON})\.?,?(?:\s+(\d{{4}}))?\b", re.I)
RE_MON_D_Y = re.compile(rf"\b({_MON})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", re.I)
RE_MON_Y = re.compile(rf"\b({_MON})\.?\s+(\d{{4}})\b", re.I)
RE_TIME_24 = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)(?:\s*(am|pm|a\.m\.|p\.m\.))?", re.I)
RE_TIME_12 = re.compile(r"\b(1[0-2]|0?[1-9])\s*(am|pm|a\.m\.|p\.m\.)", re.I)
RE_CODE = re.compile(r"\b(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{3,}\b")
RE_ORDINAL = re.compile(r"^(\d+)(st|nd|rd|th)$", re.I)
RE_AMOUNT = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr|l|k)?\b(\s*%)?",
    re.I,
)

UNIT = {"lakh": Decimal(100_000), "lakhs": Decimal(100_000), "lac": Decimal(100_000),
        "lacs": Decimal(100_000), "l": Decimal(100_000), "crore": Decimal(10_000_000),
        "crores": Decimal(10_000_000), "cr": Decimal(10_000_000), "k": Decimal(1000)}


@dataclass(frozen=True)
class PartialDate:
    day: int | None
    month: int
    year: int | None

    def matches(self, d: date) -> bool:
        return (
            self.month == d.month
            and (self.day is None or self.day == d.day)
            and (self.year is None or self.year == d.year)
        )


@dataclass(frozen=True)
class Num:
    value: Decimal
    tolerance: Decimal  # allowed rounding when the draft used lakh/crore shorthand


@dataclass
class Extracted:
    numbers: list[tuple[str, Num]]
    dates: list[tuple[str, PartialDate]]
    times: list[tuple[str, str]]
    codes: list[str]


def _month(token: str) -> int:
    return MONTHS[token.lower().rstrip(".")]


def _to_24h(h: int, m: int, ampm: str | None) -> str:
    if ampm:
        ap = ampm.lower().replace(".", "")
        if ap == "pm" and h != 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
    return f"{h:02d}:{m:02d}"


def _blank(text: str, span: tuple[int, int]) -> str:
    return text[: span[0]] + " " * (span[1] - span[0]) + text[span[1]:]


def extract(text: str) -> Extracted:
    """Pull every date, time, code and number out of free text."""
    out = Extracted([], [], [], [])
    work = text

    def take(regex: re.Pattern[str], handler) -> None:  # type: ignore[no-untyped-def]
        nonlocal work
        for m in list(regex.finditer(work)):
            if handler(m):
                work = _blank(work, m.span())

    def iso(m: re.Match[str]) -> bool:
        try:
            d = date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return False
        out.dates.append((m[0], PartialDate(d.day, d.month, d.year)))
        return True

    def dmy(m: re.Match[str]) -> bool:
        try:
            d = date(int(m[3]), int(m[2]), int(m[1]))
        except ValueError:
            return False
        out.dates.append((m[0], PartialDate(d.day, d.month, d.year)))
        return True

    def d_mon_y(m: re.Match[str]) -> bool:
        day = int(m[1])
        if not 1 <= day <= 31:
            return False
        out.dates.append((m[0], PartialDate(day, _month(m[2]), int(m[3]) if m[3] else None)))
        return True

    def mon_d_y(m: re.Match[str]) -> bool:
        day = int(m[2])
        if not 1 <= day <= 31:
            return False
        out.dates.append((m[0], PartialDate(day, _month(m[1]), int(m[3]) if m[3] else None)))
        return True

    def mon_y(m: re.Match[str]) -> bool:
        out.dates.append((m[0], PartialDate(None, _month(m[1]), int(m[2]))))
        return True

    def t24(m: re.Match[str]) -> bool:
        out.times.append((m[0], _to_24h(int(m[1]), int(m[2]), m[3])))
        return True

    def t12(m: re.Match[str]) -> bool:
        out.times.append((m[0], _to_24h(int(m[1]), 0, m[2])))
        return True

    take(RE_ISO_DATE, iso)
    take(RE_DMY_NUM, dmy)
    take(RE_D_MON_Y, d_mon_y)
    take(RE_MON_D_Y, mon_d_y)
    take(RE_MON_Y, mon_y)
    take(RE_TIME_24, t24)
    take(RE_TIME_12, t12)

    def code(m: re.Match[str]) -> bool:
        tok = m[0]
        om = RE_ORDINAL.match(tok)
        if om:  # 2nd, 5th -> plain number, handled below
            work_num = om[1]
            out.numbers.append((tok, Num(Decimal(work_num), Decimal(0))))
            return True
        unit_m = re.fullmatch(r"(\d+(?:\.\d+)?)(k|l|cr|lakh|crore)", tok, re.I)
        if unit_m:  # "5k", "2cr" are amounts, not codes
            return False
        out.codes.append(tok)
        return True

    take(RE_CODE, code)

    for m in RE_AMOUNT.finditer(work):
        raw = m[1].rstrip(",")
        try:
            val = Decimal(raw.replace(",", ""))
        except InvalidOperation:
            continue
        unit = (m[2] or "").lower()
        if unit in UNIT:
            decimals = len(raw.split(".")[1]) if "." in raw else 0
            mult = UNIT[unit]
            out.numbers.append((m[0].strip(), Num(val * mult,
                                                  Decimal("0.5") * Decimal(10) ** -decimals * mult)))
        else:
            out.numbers.append((m[0].strip(), Num(val, Decimal(0))))
    return out


# ---------------------------------------------------------------------------
# Facts side
# ---------------------------------------------------------------------------

@dataclass
class FactValues:
    numbers: set[Decimal]
    dates: set[date]
    times: set[str]
    codes: set[str]
    month_years: set[tuple[int, int]]


def _parse_date_str(s: str) -> date | None:
    try:
        if len(s) == 10:
            return date.fromisoformat(s)
        return datetime.fromisoformat(s).date()
    except ValueError:
        return None


def fact_values(facts: Any) -> FactValues:
    fv = FactValues(set(), set(), set(), set(), set())

    def add_date(d: date) -> None:
        fv.dates.add(d)
        fv.month_years.add((d.month, d.year))
        # the parts of a date may legitimately appear on their own ("on the 5th", "2027")
        fv.numbers.update({Decimal(d.day), Decimal(d.year)})

    def walk(v: Any) -> None:
        if v is None or isinstance(v, bool):
            return
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list | tuple | set):
            for x in v:
                walk(x)
        elif isinstance(v, datetime):
            add_date(v.date())
            fv.times.add(v.strftime("%H:%M"))
        elif isinstance(v, date):
            add_date(v)
        elif isinstance(v, int | float | Decimal):
            fv.numbers.add(Decimal(str(v)))
        elif isinstance(v, str):
            s = v.strip()
            d = _parse_date_str(s) if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", s) else None
            if d:
                add_date(d)
                if "T" in s or " " in s:
                    try:
                        fv.times.add(datetime.fromisoformat(s).strftime("%H:%M"))
                    except ValueError:
                        pass
                return
            try:
                fv.numbers.add(Decimal(s.replace(",", "").replace("₹", "")))
                return
            except InvalidOperation:
                pass
            ex = extract(s)
            for _, n in ex.numbers:
                fv.numbers.add(n.value)
            for _, pd in ex.dates:
                if pd.day and pd.year:
                    add_date(date(pd.year, pd.month, pd.day))
            fv.times.update(t for _, t in ex.times)
            fv.codes.update(c.upper() for c in ex.codes)
            fv.codes.update(c.upper() for c in re.findall(r"[A-Za-z0-9]+", s)
                            if any(ch.isdigit() for ch in c))

    walk(facts)
    return fv


def _num_ok(n: Num, allowed: set[Decimal]) -> bool:
    for a in allowed:
        if n.tolerance == 0:
            if a == n.value:
                return True
        elif abs(a - n.value) <= n.tolerance:
            return True
    return False


def check(draft: str, facts: dict[str, Any]) -> GroundingResult:
    """Return passed=True only if every numeric token in `draft` is supported by `facts`."""
    ex = extract(draft)
    fv = fact_values(facts)
    issues: list[GroundingIssue] = []
    checked: list[str] = []

    for raw, n in ex.numbers:
        checked.append(raw)
        if not _num_ok(n, fv.numbers):
            issues.append(GroundingIssue(kind="number", text=raw,
                                         reason=f"{n.value} is not in the facts"))
    for raw, pd in ex.dates:
        checked.append(raw)
        ok = any(pd.matches(d) for d in fv.dates)
        if not ok and pd.day is None:
            ok = (pd.month, pd.year) in fv.month_years
        if not ok:
            issues.append(GroundingIssue(kind="date", text=raw, reason="date not in the facts"))
    for raw, t in ex.times:
        checked.append(raw)
        if t not in fv.times:
            issues.append(GroundingIssue(kind="time", text=raw, reason=f"time {t} not in facts"))
    for c in ex.codes:
        checked.append(c)
        if c.upper() not in fv.codes:
            issues.append(GroundingIssue(kind="code", text=c, reason="identifier not in facts"))

    return GroundingResult(passed=not issues, issues=issues, checked=checked)
