# Changelog

## [1.1.0] UI/UX redesign: "Cheque & Draft Security Print" — 2026-11-29

### Changed
- Whole Streamlit UI redesigned with Impeccable (Operate mode) and taste-skill rules: navy
  security-ink rail (mark, role, simulated clock above the navigation), cheque-paper ground, Public
  Sans + JetBrains Mono (self-hosted, tabular figures), one ink-blue action colour, 3px radii,
  Material icons (no emoji), buttons step on hover and press on click.
- KPI amount boxes edged with a guilloché rule; severity always glyph + word (filled diamond,
  dot, half, hollow), never colour alone; zero figures muted.
- Daily Ops Brief: desk sections as ruled ledgers with "Review" links; labelled Advance controls.
- Approval Queue: the selected draft is printed as an instrument with its IDs and figures on a
  MICR-style band beside a typed facts table; approved drafts show an A/C PAYEE crossing.
- Tables format dates as "07 Dec 2026"; facts show money in Indian format.
- `PRODUCT.md`, `DESIGN.md` and `.impeccable/design.json` record the product and visual system.

## [1.0.0] Phase 5: deploy and polish — 2026-11-29

### Added
- First-start bootstrap: the app generates the seed-42 demo and runs 7 Dec when no database
  exists (Streamlit Community Cloud ready; `OPSPILOT_AUTO_GENERATE=0` to disable).
- `run_daily --advance` and `.github/workflows/daily.yml` (02:30 UTC = 08:00 IST, only when the
  `DATABASE_URL` secret is set).
- Golden demo test covering every Section 8 fixture and the 6 Jan *SIP saved* outcome.
- Final README (pitch, Mermaid architecture, modules, rules table, principles, deploy steps,
  limitations), `docs/demo_script.md`, `docs/eval_support.md`.

## [0.4.0] Phase 4: KYC, Partners, Research, Renewals — 2026-11-29

### Added
- M1: PAN format/type, documents, F&O income proof, rapidfuzz name match, duplicate PAN; dormant
  marking with re-KYC drafts; closure blockers. Client-facing wording separate from internal flags.
- M8: partner stats (brokerage by month, active clients, MF AUM, SIP book), payout (share − TDS),
  falling activity (with a minimum-volume floor), win-back lists, onboarding checklist, statement PDF.
- M5: SMS/WhatsApp/email versions from structured fields only, hard number/rating/disclaimer
  check that blocks distribution, opt-in + suitability filter, simulated distribution.
- M10: 30/7/1-day reminder stages, NPS minimum contribution, *renewal done* outcome
  (`product_holdings.renewed_on`).

## [0.3.0] Phase 3: Support Copilot, Compliance Watch — 2026-11-29

### Added
- `support_graph` (LangGraph): classify → injection check → client facts + KB retrieval → draft
  → grounding; flagged tickets stop with no draft. SLA timers, complaints, SCORES/ODR tracking,
  ticket-replied hook, *within SLA / breached* outcomes, evaluation report.
- `compliance_graph` (LangGraph): injection scan → extraction → Pydantic validation; review page,
  tasks on approval, uploads (PDF/text, size-limited), config impact shown but never applied.

### Fixed
- Injection pattern no longer flags ordinary "change my registered email" requests.
- Keyword classifier double-counted plural keywords.
- Table formatter crashed on empty datetime cells (NaT) once tickets were triaged; smoke tests
  now also render every page after the daily job.

## [0.2.5] Phase 2: RMS, Back Office — 2026-11-29

### Added
- M2: peak margin, 50% cash rule, penalty slabs with escalation, GST and big-move exemption,
  square-off priority, urgent MTM, two-stage stock-future expiry warning, collateral view.
- M7: contract-note SLA, delayed payouts, running-account settlement dates, capital-gains
  statement (FIFO), client statement PDF and bulk zip.

## [0.2.0] Phase 1: MF & SIP Desk, IPO Desk, Daily Ops Brief — 2026-11-29

### Added
- Pure rules: `rules/tax.py` (FIFO lots, long/short-term, tax year, LTCG harvesting headroom,
  indicative equity tax with cess), `rules/xirr.py` (Newton + bisection), `rules/mf_sip.py`
  (consecutive failures, bounce classification, ELSS unlocks, TER cost), `rules/ipo.py`
  (T+1/T+2/T+3 timeline, cut-off countdown, unblock overdue, listing gain).
- `core/portfolio.py`: FIFO holdings, XIRR, allocation, regular-vs-direct TER cost, tax-harvest
  scan, ELSS unlock calendar; `reports/portfolio_review.py` PDF.
- M3 module: SIP bounce alerts (warning / one-more-cancels / cancelled / first-debit failed),
  SIPs ending soon, internal tax-harvesting notes; outcomes *SIP saved* / *SIP cancelled*.
- M4 module: closing-day UPI chase alerts, allotment / not-allotted / rejection messages,
  unblock-overdue alerts; outcomes *IPO completed* / *IPO missed*.
- Templates for every M3/M4 draft type (Rahul's message matches the spec example exactly).
- Daily Ops Brief with role-filtered sections, severity badges, page links, KPI tiles,
  *Advance to date*.
- Pages: MF & SIP Desk, IPO & Bonds Desk (with links to the owner's full apps).
- Alerts can be raised once per event (`AlertIn.once`). Config keys
  `sip.bounce_lookback_days`, `tax.harvest_note_min_amount`, `ipo.result_message_window_days`.
- Tests (137): exact FIFO/tax/XIRR cases, SIP/IPO rules, golden Phase 1 demo test, PDF,
  page smoke tests per role.

## [0.1.0] Phase 0: Foundation — 2026-11-29

### Added
- Project scaffold (Python 3.11, Streamlit, SQLAlchemy 2, Pydantic 2), `pyproject.toml` with
  ruff and pytest config, `.env.example`, `CLAUDE.md`.
- `config/rules.yaml` with every spec rule block (`source`, `verified_on`, `note`), plus `app`,
  `market` and `ai` blocks; `core/config.py` loader with validation.
- Data model for all Section 7 tables, plus `market_index` (synthetic Nifty closes for the
  big-move exemption), `app_settings` (simulated clock) and `llm_cache`.
- Helpers: Indian money formatting (₹1,85,000 / ₹6.2 lakh / ₹1.5 crore), PAN/phone masking,
  IST dates, trading calendar (monthly expiry, T+n working days).
- Simulated clock and "as of" status helpers for generated lifecycles.
- Deterministic synthetic data generator (`seed 42`, 500 clients ≈ 135k rows in ~20 s) with all
  Section 8 fixtures, KB FAQ docs and 10 fictional sample circulars.
- Frameworks: alerts (de-duplicated), drafts + approval state machine with role permissions,
  simulated outbox, append-only audit log, outcome tracking, template engine.
- AI layer: grounding check (Indian amounts, lakh/crore, dates, times, codes), prompt-injection
  and fraud-pattern detection, Anthropic provider with caching, daily call cap and template
  fallback (default `LLM_PROVIDER=none`).
- Daily job (`run_daily`) with module registry and "Advance one day".
- UI: banner, role switcher, Daily Ops Brief shell, Approval Queue, Client 360, Audit Log,
  Rules & Settings, About.
- Tests (105) including fixture assertions, determinism, approval flow and headless UI smoke
  tests; GitHub Actions CI (ruff + pytest).
