from datetime import date, datetime
from decimal import Decimal

import pytest

from opspilot.core.formatting import (
    IST,
    format_date,
    format_date_long,
    format_day_month,
    format_inr,
    format_inr_short,
    format_time,
    group_indian,
    mask_pan,
    mask_phone,
    money,
)


@pytest.mark.parametrize("n,expected", [
    (0, "0"), (999, "999"), (1000, "1,000"), (185000, "1,85,000"), (1234567, "12,34,567"),
    (12345678, "1,23,45,678"), (-4500, "-4,500"),
])
def test_group_indian(n, expected):
    assert group_indian(n) == expected


def test_format_inr():
    assert format_inr(185000) == "₹1,85,000"
    assert format_inr(Decimal("22.5")) == "₹22.50"
    assert format_inr("26.55") == "₹26.55"
    assert format_inr(-4500) == "-₹4,500"
    assert format_inr(100, paise="always") == "₹100.00"
    assert format_inr(None) == "—"


def test_format_inr_short_lakh_crore():
    assert format_inr_short(620000) == "₹6.2 lakh"
    assert format_inr_short(185000) == "₹1.85 lakh"
    assert format_inr_short(15000000) == "₹1.5 crore"
    assert format_inr_short(45000) == "₹45,000"


def test_money_rounds_half_up():
    assert money("0.005") == Decimal("0.01")
    assert money(Decimal("4.045")) == Decimal("4.05")


def test_masking():
    assert mask_pan("ABCDE1234F") == "ABCDE****F"
    assert mask_phone("9812345621") == "98XXXXXX21"
    assert mask_phone("+91 98123 45621") == "98XXXXXX21"
    assert mask_pan(None) == "—"


def test_dates():
    d = date(2026, 12, 7)
    assert format_date(d) == "7 Dec 2026"
    assert format_date_long(d) == "Monday 7 Dec 2026"
    assert format_day_month(date(2026, 12, 5)) == "5 December"
    assert format_time(datetime(2026, 12, 7, 17, 0, tzinfo=IST)) == "5:00 pm"
