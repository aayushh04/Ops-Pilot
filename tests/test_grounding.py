"""The grounding check is the safety net for LLM drafts, so it is tested heavily."""

import pytest

from opspilot.core.ai.grounding import check, extract

RAHUL_FACTS = {
    "client_name": "Rahul Mehta",
    "sip_amount": "5000.00",
    "scheme": "Saffron Flexi Cap Fund - Regular Plan - Growth",
    "failed_on": "2026-12-05",
    "next_due": "2027-01-05",
    "consecutive_failures": 2,
}
RAHUL_TEMPLATE = (
    "Hi Rahul, your SIP of ₹5,000 in Saffron Flexi Cap Fund couldn't be debited on 5 December "
    "because of low balance. This is the second missed instalment in a row. If the January debit "
    "also fails, the SIP will be cancelled. Please keep ₹5,000 in your account before 5 January."
)


def test_template_passes():
    r = check(RAHUL_TEMPLATE, RAHUL_FACTS)
    assert r.passed, r.issues


def test_invented_amount_fails():
    r = check(RAHUL_TEMPLATE.replace("₹5,000 in your", "₹50,000 in your"), RAHUL_FACTS)
    assert not r.passed
    assert any(i.text.startswith("₹50,000") for i in r.issues)


def test_invented_date_fails():
    r = check("Please pay before 6 January.", RAHUL_FACTS)
    assert not r.passed and r.issues[0].kind == "date"


@pytest.mark.parametrize("text", [
    "Shortfall ₹1,85,000", "Shortfall Rs. 1,85,000", "Shortfall INR 185000", "Shortfall 185000",
    "Shortfall ₹1.85 lakh", "Shortfall of 1.85 lakhs",
])
def test_indian_amount_formats(text):
    assert check(text, {"required": "185000.00"}).passed


def test_lakh_rounding_tolerance():
    # ₹6.2 lakh is an acceptable rendering of 6,23,456 (rounded to 1 decimal of a lakh)
    assert check("Total shortfall ₹6.2 lakh", {"total": "623456"}).passed
    assert not check("Total shortfall ₹6.5 lakh", {"total": "623456"}).passed


def test_crore():
    assert check("Issue size ₹1.5 crore", {"size": 15000000}).passed
    assert check("Issue size ₹480 crore", {"size_cr": "480", "x": 4800000000}).passed


def test_paise_amounts():
    facts = {"penalty": "22.50", "gst": "4.05", "total": "26.55"}
    assert check("Penalty ₹22.50 + GST ₹4.05 = ₹26.55", facts).passed
    assert not check("Penalty ₹22.50 + GST ₹4.50", facts).passed


@pytest.mark.parametrize("text", [
    "on 7 Dec", "on 7 December 2026", "on Dec 7, 2026", "on 07-12-2026", "on 07/12/2026",
    "on 2026-12-07", "on 7th December",
])
def test_date_formats(text):
    assert check(text, {"date": "2026-12-07"}).passed


def test_wrong_year_fails():
    assert not check("on 7 December 2025", {"date": "2026-12-07"}).passed


def test_month_year():
    assert check("from January 2027", {"next_due": "2027-01-05"}).passed
    assert not check("from February 2027", {"next_due": "2027-01-05"}).passed


def test_times():
    facts = {"cutoff": "17:00"}
    assert check("approve before 5 pm", facts).passed
    assert check("approve before 17:00", facts).passed
    assert check("approve before 5:00 pm", facts).passed
    assert not check("approve before 6 pm", facts).passed


def test_percent():
    assert check("that is 2.43% of the margin", {"pct": "2.43"}).passed
    assert not check("that is 3.43% of the margin", {"pct": "2.43"}).passed


def test_codes_must_match_verbatim():
    facts = {"instrument": "NIFTY 29DEC2026 FUT", "client_id": "C00003"}
    assert check("your NIFTY 29DEC2026 FUT position (C00003)", facts).passed
    assert not check("your NIFTY 26JAN2027 FUT position", facts).passed


def test_ordinals_and_numbers_from_strings():
    facts = {"scheme": "Kaveri Nifty 50 Index Fund", "sip_day": 5}
    assert check("your 5th-of-month SIP in Kaveri Nifty 50 Index Fund", facts).passed
    assert check("debited on the 5th", facts).passed


def test_bare_number_must_exist():
    assert not check("You have 3 failed debits", {"failures": 2}).passed
    assert check("You have 2 failed debits", {"failures": 2}).passed


def test_phone_like_number_flagged():
    assert not check("Call us at 9876543210", {"x": 1}).passed


def test_text_without_numbers_passes():
    assert check("Please reply if you need help.", {}).passed


def test_extract_does_not_double_count_dates():
    ex = extract("Pay ₹4,500 by 8 Dec 2026")
    assert len(ex.dates) == 1
    assert [n.value for _, n in ex.numbers] == [4500]


def test_number_words_are_a_documented_limitation():
    # "two" is not checked (documented). Digits are.
    assert check("two failed debits", {}).passed
