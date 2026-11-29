"""Indian-format money, masking of personal data, and IST date helpers.

Indian digit grouping: the last three digits form one group, then groups of two:
    185000      -> 1,85,000
    12345678.5  -> 1,23,45,678.50
Large amounts are often spoken in lakh (1,00,000) and crore (1,00,00,000):
    620000      -> 6.2 lakh
    15000000    -> 1.5 crore
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
LAKH = Decimal(100_000)
CRORE = Decimal(10_000_000)

Number = int | float | Decimal | str


def to_decimal(value: Number) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        return Decimal(repr(value))
    return Decimal(str(value).replace(",", "").replace("₹", "").strip())


def money(value: Number) -> Decimal:
    """Round to paise using commercial rounding (0.005 -> 0.01)."""
    return to_decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def group_indian(integer_part: int) -> str:
    """1234567 -> '12,34,567'."""
    s = str(abs(integer_part))
    if len(s) <= 3:
        out = s
    else:
        head, tail = s[:-3], s[-3:]
        pairs = []
        while len(head) > 2:
            pairs.insert(0, head[-2:])
            head = head[:-2]
        if head:
            pairs.insert(0, head)
        out = ",".join(pairs) + "," + tail
    return ("-" if integer_part < 0 else "") + out


def format_inr(value: Number | None, paise: str = "auto", symbol: bool = True) -> str:
    """Format rupees with Indian grouping.

    paise="auto": show two decimals only if the amount has paise (₹22.50, ₹1,85,000).
    paise="always" / "never" force the behaviour.
    """
    if value is None:
        return "—"
    d = money(value)
    neg = d < 0
    d = abs(d)
    whole = int(d)
    frac = d - whole
    show_paise = paise == "always" or (paise == "auto" and frac != 0)
    if paise == "never":
        whole = int(d.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    text = group_indian(whole)
    if show_paise and paise != "never":
        text += f".{int((frac * 100).quantize(Decimal('1'))):02d}"
    prefix = "₹" if symbol else ""
    return f"-{prefix}{text}" if neg else f"{prefix}{text}"


def format_inr_short(value: Number | None, symbol: bool = True) -> str:
    """Compact form: ₹6.2 lakh, ₹1.5 crore; below 1 lakh falls back to full format."""
    if value is None:
        return "—"
    d = to_decimal(value)
    a = abs(d)
    if a >= CRORE:
        unit, div = "crore", CRORE
    elif a >= LAKH:
        unit, div = "lakh", LAKH
    else:
        return format_inr(d, symbol=symbol)
    num = (a / div).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP).normalize()
    num_s = format(num, "f")
    prefix = "₹" if symbol else ""
    sign = "-" if d < 0 else ""
    return f"{sign}{prefix}{num_s} {unit}"


def format_number_indian(value: Number) -> str:
    """Plain number with Indian grouping, keeping up to 4 decimals (e.g. units)."""
    d = to_decimal(value)
    whole = int(d)
    frac = abs(d - whole)
    text = group_indian(whole)
    if frac:
        text += format(frac.normalize(), "f")[1:]
    return text


def format_pct(value: Number, decimals: int = 2) -> str:
    q = Decimal(1).scaleb(-decimals)
    return f"{to_decimal(value).quantize(q, rounding=ROUND_HALF_UP)}%"


# ---------------------------------------------------------------------------
# Masking (privacy by default)
# ---------------------------------------------------------------------------

def mask_pan(pan: str | None) -> str:
    """ABCDE1234F -> ABCDE****F (the 4 digits are hidden)."""
    if not pan:
        return "—"
    pan = pan.strip().upper()
    if len(pan) != 10:
        return "*" * len(pan)
    return pan[:5] + "****" + pan[-1]


def mask_phone(phone: str | None) -> str:
    """9812345621 -> 98XXXXXX21. A +91/0 prefix is dropped first."""
    if not phone:
        return "—"
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) > 10:
        digits = digits[-10:]
    if len(digits) < 4:
        return "X" * len(digits)
    return digits[:2] + "X" * (len(digits) - 4) + digits[-2:]


def mask_email(email: str | None) -> str:
    if not email or "@" not in email:
        return "—"
    user, domain = email.split("@", 1)
    return (user[:2] + "***@" + domain) if len(user) > 2 else ("***@" + domain)


def mask_account(ref: str | None) -> str:
    """Keep only the last 4 characters of an account / policy reference."""
    if not ref:
        return "—"
    return "XXXX" + ref[-4:] if len(ref) > 4 else ref


# ---------------------------------------------------------------------------
# Dates (IST everywhere)
# ---------------------------------------------------------------------------

def to_ist(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def now_ist() -> datetime:
    return datetime.now(tz=IST)


def format_date(d: date | datetime | None) -> str:
    """7 Dec 2026"""
    if d is None:
        return "—"
    return f"{d.day} {d.strftime('%b')} {d.year}"


def format_date_long(d: date) -> str:
    """Monday 7 Dec 2026"""
    return f"{d.strftime('%A')} {d.day} {d.strftime('%b')} {d.year}"


def format_day_month(d: date) -> str:
    """5 December (used in client messages)"""
    return f"{d.day} {d.strftime('%B')}"


def format_time(dt: datetime) -> str:
    """8:00 am"""
    dt = to_ist(dt)
    hour = dt.hour % 12 or 12
    return f"{hour}:{dt.minute:02d} {'am' if dt.hour < 12 else 'pm'}"


def format_datetime(dt: datetime | None) -> str:
    if dt is None:
        return "—"
    dt = to_ist(dt)
    return f"{format_date(dt)}, {format_time(dt)}"
