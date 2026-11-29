"""Capital gains: FIFO lot matching, long/short-term classification, indicative tax.

Plain-English summary (tax year 2026-27, values from rules.yaml `tax`):
- When you sell units, the *oldest* units you bought are treated as sold first (FIFO).
- Equity (shares, equity mutual funds) held for MORE than 12 months is long-term.
  Short-term gains (STCG) are taxed at 20%. Long-term gains (LTCG) are taxed at 12.5%,
  but only on the part above ₹1.25 lakh per tax year (the exemption).
- Debt funds bought after 1 Apr 2023 are taxed at the investor's slab rate regardless of
  holding period, so we only report them as "taxed at your slab rate".
- A 4% health & education cess applies on top of the tax.
- India's tax year runs 1 April to 31 March: 7 Dec 2026 falls in tax year 2026-27.

All outputs are indicative and are never presented as tax advice.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from opspilot.core.config import rule
from opspilot.core.formatting import money

ZERO = Decimal("0")


@dataclass
class Lot:
    """Units bought together on one date at one price."""

    buy_date: date
    units: Decimal
    price: Decimal  # cost per unit (NAV or share price)


@dataclass(frozen=True)
class Txn:
    date: date
    side: str  # "buy" | "sell"
    units: Decimal
    price: Decimal


@dataclass(frozen=True)
class RealisedGain:
    buy_date: date
    sell_date: date
    units: Decimal
    buy_price: Decimal
    sell_price: Decimal
    gain: Decimal
    term: str  # "long" | "short"


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    last = [31, 29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28, 31, 30, 31, 30,
            31, 31, 30, 31, 30, 31][month - 1]
    return date(year, month, min(d.day, last))


def is_long_term(buy: date, sell: date, months: int | None = None) -> bool:
    """Equity is long-term if held for MORE than `months` (default 12) months."""
    months = int(rule("tax.equity_long_term_months")) if months is None else months
    return sell > add_months(buy, months)


def fifo(txns: list[Txn]) -> tuple[list[RealisedGain], list[Lot]]:
    """Match every sale against the oldest open lots. Returns (realised gains, open lots).

    Example (spec test): buy 100 @ ₹10 (Jan 2025), buy 100 @ ₹12 (Mar 2026), sell 150 @ ₹15
    (Dec 2026). FIFO sells all 100 of the first lot (held > 12 months -> long-term gain
    100 x (15 - 10) = ₹500) and 50 of the second (short-term gain 50 x (15 - 12) = ₹150).
    """
    lots: deque[Lot] = deque()
    realised: list[RealisedGain] = []
    for t in sorted(txns, key=lambda x: (x.date, 0 if x.side == "buy" else 1)):
        if t.side == "buy":
            lots.append(Lot(t.date, Decimal(t.units), Decimal(t.price)))
            continue
        left = Decimal(t.units)
        while left > 0:
            if not lots:
                raise ValueError(f"Sale on {t.date} exceeds units held")
            lot = lots[0]
            take = min(left, lot.units)
            gain = money(take * (Decimal(t.price) - lot.price))
            realised.append(RealisedGain(lot.buy_date, t.date, take, lot.price, Decimal(t.price),
                                         gain, "long" if is_long_term(lot.buy_date, t.date) else "short"))
            lot.units -= take
            left -= take
            if lot.units == 0:
                lots.popleft()
    return realised, list(lots)


def tax_year_start(d: date) -> date:
    """1 April of the tax year containing d."""
    return date(d.year if d.month >= 4 else d.year - 1, 4, 1)


def tax_year_end(d: date) -> date:
    return date(tax_year_start(d).year + 1, 3, 31)


def tax_year_label(d: date) -> str:
    s = tax_year_start(d).year
    return f"{s}-{str(s + 1)[-2:]}"


def unrealised_long_term_gain(lots: list[Lot], price_today: Decimal, today: date) -> Decimal:
    """Sum of *positive* gains on open lots already held long-term.

    Only gaining lots count: to harvest gains you would sell the lots that are in profit.
    """
    total = ZERO
    for lot in lots:
        if is_long_term(lot.buy_date, today):
            g = lot.units * (price_today - lot.price)
            if g > 0:
                total += g
    return money(total)


@dataclass(frozen=True)
class HarvestNote:
    realised_ltcg: Decimal
    exemption: Decimal
    headroom: Decimal
    unrealised_lt_gain: Decimal
    harvestable: Decimal


def ltcg_harvest(realised_ltcg: Decimal, unrealised_lt_gain: Decimal) -> HarvestNote:
    """How much long-term gain can still be booked tax-free this tax year.

    headroom    = max(0, exemption - LTCG already realised this year)
    harvestable = min(headroom, unrealised long-term gains)
    e.g. Neha: exemption 1,25,000 - realised 40,000 = headroom 85,000; she has 1,10,000 of
    unrealised LT gains, so 85,000 can be booked (and reinvested) without LTCG tax.
    """
    exemption = Decimal(str(rule("tax.equity_ltcg_exemption")))
    headroom = max(ZERO, exemption - realised_ltcg)
    return HarvestNote(money(realised_ltcg), money(exemption), money(headroom),
                       money(unrealised_lt_gain), money(min(headroom, unrealised_lt_gain)))


@dataclass(frozen=True)
class EquityTax:
    stcg: Decimal
    ltcg: Decimal
    ltcg_exempt: Decimal
    ltcg_taxable: Decimal
    stcg_tax: Decimal
    ltcg_tax: Decimal
    cess: Decimal
    total: Decimal


def equity_tax(stcg: Decimal, ltcg: Decimal) -> EquityTax:
    """Indicative tax on equity gains for one tax year (losses are not set off here)."""
    stcg_rate = Decimal(str(rule("tax.equity_stcg_rate_pct"))) / 100
    ltcg_rate = Decimal(str(rule("tax.equity_ltcg_rate_pct"))) / 100
    cess_rate = Decimal(str(rule("tax.cess_pct"))) / 100
    exemption = Decimal(str(rule("tax.equity_ltcg_exemption")))
    stcg_pos, ltcg_pos = max(ZERO, stcg), max(ZERO, ltcg)
    exempt = min(ltcg_pos, exemption)
    taxable = ltcg_pos - exempt
    s_tax, l_tax = money(stcg_pos * stcg_rate), money(taxable * ltcg_rate)
    cess = money((s_tax + l_tax) * cess_rate)
    return EquityTax(money(stcg), money(ltcg), money(exempt), money(taxable), s_tax, l_tax, cess,
                     money(s_tax + l_tax + cess))
