"""SQLAlchemy tables (Section 7 of the spec).

Conventions
- Integer surrogate key `id` on most tables, plus a readable ID (C00001, P001 ...)
  used for foreign keys and in the UI.
- Money: Numeric(14, 2) in INR. NAV/units: Numeric(18, 4).
- Timestamps: timezone-aware. Stored as UTC, returned in IST (see TZDateTime).

Time model
- The generator writes events through the end date (e.g. Jan 2027). The app has a
  simulated "today"; every query must filter to rows dated on or before it.
- Generated lifecycle facts carry timestamps (processed_at, mandate_responded_at ...)
  so their status *as of* any simulated date can be derived (see core/asof.py).
- Workflow state that OpsPilot itself changes (alerts, drafts, ticket handling)
  lives in normal status columns.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from opspilot.core.formatting import IST

MONEY = Numeric(14, 2)
PRECISE = Numeric(18, 4)


class TZDateTime(TypeDecorator):
    """Store aware datetimes as naive UTC; return them as aware IST datetimes."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=IST)
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC).astimezone(IST)


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


# ---------------------------------------------------------------------------
# People and organisation
# ---------------------------------------------------------------------------

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(30))


class Partner(Base):
    __tablename__ = "partners"
    id: Mapped[int] = mapped_column(primary_key=True)
    partner_id: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(20))  # franchisee|remisier|channel|digital|e2e
    city: Mapped[str] = mapped_column(String(60))
    state: Mapped[str] = mapped_column(String(60))
    revenue_share_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    onboarding_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20))  # active|onboarding|inactive


class Client(Base):
    __tablename__ = "clients"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    pan: Mapped[str] = mapped_column(String(10))
    phone: Mapped[str] = mapped_column(String(15))
    email: Mapped[str] = mapped_column(String(120))
    city: Mapped[str] = mapped_column(String(60))
    state: Mapped[str] = mapped_column(String(60))
    risk_profile: Mapped[str] = mapped_column(String(20))  # conservative|moderate|aggressive
    seg_equity: Mapped[bool] = mapped_column(Boolean, default=True)
    seg_fno: Mapped[bool] = mapped_column(Boolean, default=False)
    seg_commodity: Mapped[bool] = mapped_column(Boolean, default=False)
    seg_currency: Mapped[bool] = mapped_column(Boolean, default=False)
    seg_mf: Mapped[bool] = mapped_column(Boolean, default=False)
    account_status: Mapped[str] = mapped_column(String(20))  # active|dormant|closed
    kyc_status: Mapped[str] = mapped_column(String(20))  # verified|pending|rekyc_due
    onboarding_date: Mapped[date] = mapped_column(Date)
    last_trade_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    partner_id: Mapped[str | None] = mapped_column(ForeignKey("partners.partner_id"), nullable=True)
    rm_id: Mapped[str] = mapped_column(ForeignKey("users.user_id"))
    bank_name: Mapped[str] = mapped_column(String(80))
    depository: Mapped[str] = mapped_column(String(10))  # NSDL|CDSL
    research_opt_in: Mapped[bool] = mapped_column(Boolean, default=False)
    settlement_frequency: Mapped[str] = mapped_column(String(10))  # monthly|quarterly


# ---------------------------------------------------------------------------
# Onboarding
# ---------------------------------------------------------------------------

class KycApplication(Base):
    __tablename__ = "kyc_applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    app_id: Mapped[str] = mapped_column(String(12), unique=True)
    applicant_name: Mapped[str] = mapped_column(String(120))
    pan: Mapped[str] = mapped_column(String(12))
    name_on_pan: Mapped[str] = mapped_column(String(120))
    name_on_bank: Mapped[str] = mapped_column(String(120))
    docs: Mapped[dict[str, Any]] = mapped_column(JSON)  # {pan: true, address_proof: false, ...}
    segments_requested: Mapped[list[Any]] = mapped_column(JSON)
    submitted_at: Mapped[datetime] = mapped_column(TZDateTime)
    status: Mapped[str] = mapped_column(String(20))  # submitted|flagged|approved|rejected
    flags: Mapped[list[Any]] = mapped_column(JSON, default=list)


class ClosureRequest(Base):
    __tablename__ = "closure_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(String(12), unique=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    requested_at: Mapped[datetime] = mapped_column(TZDateTime)
    status: Mapped[str] = mapped_column(String(20))  # open|blocked|closed


# ---------------------------------------------------------------------------
# Money and trading
# ---------------------------------------------------------------------------

class LedgerEntry(Base):
    __tablename__ = "ledger"
    entry_id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    # payin|payout|brokerage|mtm|charges|dp_charges|penalty|settlement
    type: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal] = mapped_column(MONEY)  # signed: + credit to client, - debit
    narration: Mapped[str] = mapped_column(String(200))
    running_balance: Mapped[Decimal] = mapped_column(MONEY)


class Payout(Base):
    __tablename__ = "payouts"
    id: Mapped[int] = mapped_column(primary_key=True)
    payout_id: Mapped[str] = mapped_column(String(12), unique=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    requested_at: Mapped[datetime] = mapped_column(TZDateTime)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[str] = mapped_column(String(20))  # final status: requested|processed|failed
    processed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    utr: Mapped[str | None] = mapped_column(String(30), nullable=True)


class Trade(Base):
    __tablename__ = "trades"
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_id: Mapped[str] = mapped_column(String(12), unique=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    segment: Mapped[str] = mapped_column(String(12))  # equity|fno|commodity|currency
    symbol: Mapped[str] = mapped_column(String(40))
    isin: Mapped[str | None] = mapped_column(String(12), nullable=True)
    side: Mapped[str] = mapped_column(String(4))  # BUY|SELL
    qty: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(MONEY)
    brokerage: Mapped[Decimal] = mapped_column(MONEY)
    contract_note_sent_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


class FnoPosition(Base):
    __tablename__ = "fno_positions"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    as_of_date: Mapped[date] = mapped_column(Date, index=True)
    instrument: Mapped[str] = mapped_column(String(40))  # e.g. NIFTY 29DEC2026 FUT
    instrument_type: Mapped[str] = mapped_column(String(12))  # index_fut|stock_fut|option
    lots: Mapped[int] = mapped_column(Integer)  # +long / -short
    lot_size: Mapped[int] = mapped_column(Integer)
    avg_price: Mapped[Decimal] = mapped_column(MONEY)
    settlement_price: Mapped[Decimal] = mapped_column(MONEY)
    mtm: Mapped[Decimal] = mapped_column(MONEY)
    expiry_date: Mapped[date] = mapped_column(Date)


class MarginSnapshot(Base):
    __tablename__ = "margin_snapshots"
    __table_args__ = (Index("ix_margin_client_date", "client_id", "date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"))
    date: Mapped[date] = mapped_column(Date, index=True)
    snapshot_no: Mapped[int] = mapped_column(Integer)  # 1-4
    time: Mapped[str] = mapped_column(String(5))  # HH:MM
    required_margin: Mapped[Decimal] = mapped_column(MONEY)
    cash_available: Mapped[Decimal] = mapped_column(MONEY)
    collateral_value_post_haircut: Mapped[Decimal] = mapped_column(MONEY)


class Holding(Base):
    __tablename__ = "holdings"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    isin: Mapped[str] = mapped_column(String(12))
    symbol: Mapped[str] = mapped_column(String(20))
    qty: Mapped[int] = mapped_column(Integer)
    avg_cost: Mapped[Decimal] = mapped_column(MONEY)
    ltp: Mapped[Decimal] = mapped_column(MONEY)
    pledged_qty: Mapped[int] = mapped_column(Integer, default=0)
    haircut_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))


class MarketIndex(Base):
    """Synthetic index closes (Nifty), used for the big-move penalty exemption."""

    __tablename__ = "market_index"
    __table_args__ = (UniqueConstraint("index_name", "date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    index_name: Mapped[str] = mapped_column(String(20))
    date: Mapped[date] = mapped_column(Date, index=True)
    close: Mapped[Decimal] = mapped_column(MONEY)


# ---------------------------------------------------------------------------
# Mutual funds
# ---------------------------------------------------------------------------

class MfScheme(Base):
    __tablename__ = "mf_schemes"
    id: Mapped[int] = mapped_column(primary_key=True)
    scheme_code: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    amc: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(20))
    asset_class: Mapped[str] = mapped_column(String(10))  # equity|debt|hybrid
    plan: Mapped[str] = mapped_column(String(10))  # regular|direct
    ter_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    # links a regular plan to its direct twin (for the TER cost comparison)
    direct_scheme_code: Mapped[str | None] = mapped_column(String(10), nullable=True)


class MfNav(Base):
    __tablename__ = "mf_nav"
    __table_args__ = (UniqueConstraint("scheme_code", "date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    scheme_code: Mapped[str] = mapped_column(ForeignKey("mf_schemes.scheme_code"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    nav: Mapped[Decimal] = mapped_column(PRECISE)


class MfTransaction(Base):
    __tablename__ = "mf_transactions"
    txn_id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    scheme_code: Mapped[str] = mapped_column(ForeignKey("mf_schemes.scheme_code"))
    date: Mapped[date] = mapped_column(Date, index=True)
    type: Mapped[str] = mapped_column(String(12))  # purchase|sip|redemption|switch_in|switch_out
    units: Mapped[Decimal] = mapped_column(PRECISE)
    nav: Mapped[Decimal] = mapped_column(PRECISE)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    sip_id: Mapped[str | None] = mapped_column(String(12), nullable=True)


class SipMandate(Base):
    __tablename__ = "sip_mandates"
    id: Mapped[int] = mapped_column(primary_key=True)
    sip_id: Mapped[str] = mapped_column(String(12), unique=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    scheme_code: Mapped[str] = mapped_column(ForeignKey("mf_schemes.scheme_code"))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    sip_day: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12))  # active|cancelled|completed|paused
    bank_name: Mapped[str] = mapped_column(String(80))
    cancelled_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class SipDebit(Base):
    __tablename__ = "sip_debits"
    id: Mapped[int] = mapped_column(primary_key=True)
    sip_id: Mapped[str] = mapped_column(ForeignKey("sip_mandates.sip_id"), index=True)
    due_date: Mapped[date] = mapped_column(Date, index=True)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[str] = mapped_column(String(10))  # success|failed
    # insufficient_funds|mandate_expired|account_closed|technical
    failure_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)


# ---------------------------------------------------------------------------
# IPOs, bonds, other products
# ---------------------------------------------------------------------------

class Ipo(Base):
    __tablename__ = "ipos"
    id: Mapped[int] = mapped_column(primary_key=True)
    ipo_id: Mapped[str] = mapped_column(String(10), unique=True)
    company: Mapped[str] = mapped_column(String(120))
    issue_type: Mapped[str] = mapped_column(String(10))  # mainboard|sme
    open_date: Mapped[date] = mapped_column(Date)
    close_date: Mapped[date] = mapped_column(Date)
    price_low: Mapped[Decimal] = mapped_column(MONEY)
    price_high: Mapped[Decimal] = mapped_column(MONEY)
    lot_size: Mapped[int] = mapped_column(Integer)
    issue_size_cr: Mapped[Decimal] = mapped_column(MONEY)
    fresh_issue_cr: Mapped[Decimal] = mapped_column(MONEY)
    ofs_cr: Mapped[Decimal] = mapped_column(MONEY)
    allotment_date: Mapped[date] = mapped_column(Date)
    listing_date: Mapped[date] = mapped_column(Date)
    final_issue_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    listing_price: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    status: Mapped[str] = mapped_column(String(12))  # final status; use asof.ipo_status()


class IpoApplication(Base):
    __tablename__ = "ipo_applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    app_id: Mapped[str] = mapped_column(String(12), unique=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    ipo_id: Mapped[str] = mapped_column(ForeignKey("ipos.ipo_id"), index=True)
    category: Mapped[str] = mapped_column(String(10))  # retail|shni|bhni
    lots: Mapped[int] = mapped_column(Integer)
    bid_price: Mapped[Decimal] = mapped_column(MONEY)
    amount_blocked: Mapped[Decimal] = mapped_column(MONEY)
    submitted_at: Mapped[datetime] = mapped_column(TZDateTime)
    # Final mandate outcome. 'pending' here means the client never responded.
    upi_mandate_status: Mapped[str] = mapped_column(String(10))  # pending|accepted|rejected|expired
    # When the (synthetic) client responded to the mandate; None = never.
    mandate_responded_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    # submitted|valid|rejected|allotted|not_allotted (final)
    application_status: Mapped[str] = mapped_column(String(14))
    rejection_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    allotted_shares: Mapped[int] = mapped_column(Integer, default=0)
    unblock_status: Mapped[str] = mapped_column(String(10))  # na|pending|done
    unblocked_at: Mapped[date | None] = mapped_column(Date, nullable=True)


class ProductHolding(Base):
    __tablename__ = "product_holdings"
    id: Mapped[int] = mapped_column(primary_key=True)
    holding_id: Mapped[str] = mapped_column(String(12), unique=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    product_type: Mapped[str] = mapped_column(String(12))  # fd|ncd|insurance|nps
    provider: Mapped[str] = mapped_column(String(120))
    reference: Mapped[str] = mapped_column(String(30))  # stored masked
    amount: Mapped[Decimal] = mapped_column(MONEY)
    start_date: Mapped[date] = mapped_column(Date)
    maturity_or_renewal_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(12))  # active|matured|renewed|lapsed
    # synthetic: when the client renewed / rolled it over (None = not renewed)
    renewed_on: Mapped[date | None] = mapped_column(Date, nullable=True)


# ---------------------------------------------------------------------------
# Research, support, compliance
# ---------------------------------------------------------------------------

class ResearchNote(Base):
    __tablename__ = "research_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    note_id: Mapped[str] = mapped_column(String(10), unique=True)
    analyst_name: Mapped[str] = mapped_column(String(80))
    analyst_reg_no: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    rating: Mapped[str] = mapped_column(String(20))
    target_price: Mapped[Decimal] = mapped_column(MONEY)
    stop_loss: Mapped[Decimal] = mapped_column(MONEY)
    suitable_risk_profiles: Mapped[list[Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(TZDateTime)
    status: Mapped[str] = mapped_column(String(12))  # draft|approved|distributed


class Distribution(Base):
    __tablename__ = "distributions"
    id: Mapped[int] = mapped_column(primary_key=True)
    note_id: Mapped[str] = mapped_column(ForeignKey("research_notes.note_id"), index=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"))
    channel: Mapped[str] = mapped_column(String(12))
    sent_at: Mapped[datetime] = mapped_column(TZDateTime)


class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[str] = mapped_column(String(12), unique=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    channel: Mapped[str] = mapped_column(String(10))  # whatsapp|email|phone
    received_at: Mapped[datetime] = mapped_column(TZDateTime, index=True)
    text: Mapped[str] = mapped_column(Text)
    true_category: Mapped[str] = mapped_column(String(20))  # evaluation only, hidden in UI
    predicted_category: Mapped[str | None] = mapped_column(String(20), nullable=True)
    injection_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(12))  # new|drafted|replied|escalated|closed
    sla_due_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    assigned_to: Mapped[str | None] = mapped_column(String(80), nullable=True)


class Complaint(Base):
    __tablename__ = "complaints"
    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[str] = mapped_column(String(12), unique=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    source: Mapped[str] = mapped_column(String(10))  # direct|scores|odr
    received_at: Mapped[datetime] = mapped_column(TZDateTime)
    due_at: Mapped[datetime] = mapped_column(TZDateTime)
    status: Mapped[str] = mapped_column(String(12))  # open|resolved|escalated
    summary: Mapped[str] = mapped_column(Text)


class Circular(Base):
    __tablename__ = "circulars"
    id: Mapped[int] = mapped_column(primary_key=True)
    circular_id: Mapped[str] = mapped_column(String(12), unique=True)
    issuer: Mapped[str] = mapped_column(String(10))  # SEBI|NSE|BSE|MCX|NSDL|CDSL
    date: Mapped[date] = mapped_column(Date)
    title: Mapped[str] = mapped_column(String(240))
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(10))  # sample|upload
    extraction: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    review_status: Mapped[str] = mapped_column(String(10))  # new|reviewed


class KbDoc(Base):
    __tablename__ = "kb_docs"
    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[str] = mapped_column(String(10), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    tags: Mapped[list[Any]] = mapped_column(JSON)


# ---------------------------------------------------------------------------
# Framework tables
# ---------------------------------------------------------------------------

class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint(
            "module", "alert_type", "entity_type", "entity_id", "created_for_date",
            name="uq_alert_dedupe",
        ),
    )
    alert_id: Mapped[int] = mapped_column(primary_key=True)
    module: Mapped[str] = mapped_column(String(10), index=True)
    alert_type: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(10))  # info|warning|high|critical
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[str] = mapped_column(String(40))
    client_id: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(240))
    facts: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_for_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(10), default="open")
    resolved_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)


class Draft(Base):
    __tablename__ = "drafts"
    draft_id: Mapped[int] = mapped_column(primary_key=True)
    alert_id: Mapped[int | None] = mapped_column(ForeignKey("alerts.alert_id"), nullable=True)
    client_id: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    module: Mapped[str] = mapped_column(String(10), index=True)
    channel: Mapped[str] = mapped_column(String(12))  # whatsapp|sms|email|internal
    audience: Mapped[str] = mapped_column(String(10))  # client|internal
    body: Mapped[str] = mapped_column(Text)
    facts: Mapped[dict[str, Any]] = mapped_column(JSON)
    generator: Mapped[str] = mapped_column(String(10))  # template|llm
    grounding_passed: Mapped[bool] = mapped_column(Boolean)
    grounding_issues: Mapped[list[Any]] = mapped_column(JSON, default=list)
    # every generation attempt: [{generator, grounding_passed, issues}]
    generation_log: Mapped[list[Any]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16))  # draft|approved|rejected|sent_simulated
    created_at: Mapped[datetime] = mapped_column(TZDateTime)
    approved_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    rejected_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    edited: Mapped[bool] = mapped_column(Boolean, default=False)


class OutboxMessage(Base):
    __tablename__ = "outbox"
    message_id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("drafts.draft_id"), unique=True)
    client_id: Mapped[str | None] = mapped_column(String(10), nullable=True)
    channel: Mapped[str] = mapped_column(String(12))
    body: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(TZDateTime)  # simulated


class Task(Base):
    __tablename__ = "tasks"
    task_id: Mapped[int] = mapped_column(primary_key=True)
    module: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(240))
    owner_role: Mapped[str] = mapped_column(String(30))
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="open")
    source: Mapped[str | None] = mapped_column(String(40), nullable=True)


class Outcome(Base):
    __tablename__ = "outcomes"
    outcome_id: Mapped[int] = mapped_column(primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.alert_id"), index=True)
    # sip_saved|sip_cancelled|shortfall_resolved|ipo_completed|ipo_missed|
    # ticket_within_sla|ticket_breached|renewal_done
    outcome_type: Mapped[str] = mapped_column(String(24))
    value: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(TZDateTime)
    recorded_for_date: Mapped[date] = mapped_column(Date)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(TZDateTime, index=True)  # real wall-clock (IST)
    sim_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # simulated today
    user: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(30))
    action: Mapped[str] = mapped_column(String(40), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    before: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class DailyBrief(Base):
    __tablename__ = "daily_briefs"
    brief_date: Mapped[date] = mapped_column(Date, primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    generated_at: Mapped[datetime] = mapped_column(TZDateTime)


class AppSetting(Base):
    """Key/value app state (simulated today, data seed ...)."""

    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(400))


class LlmCache(Base):
    """Cache of LLM responses keyed by hash(task, facts, model); plus a daily call counter."""

    __tablename__ = "llm_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    task: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(60))
    response: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TZDateTime)
