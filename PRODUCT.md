# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary viewer: the project owner, a final-year AI student preparing for a finance interview
(mutual funds and IPO desk at a full-service Indian broker), demonstrating OpsPilot on a laptop
to finance interviewers in a roughly three-minute guided walkthrough. Interviewers must grasp
what each screen does at a glance and find it credible as a real broker operations tool.

Simulated in-product users (roles the demo switches between): Admin, relationship manager,
MF desk, IPO desk, RMS dealer, research analyst, customer care, back office, partner desk,
compliance officer. Each sees only its own modules.

## Product Purpose

OpsPilot automates a broker's daily checking work: it collects the day's data, applies tested
rules, drafts a message per issue, waits for a human to approve it, and tracks the outcome.
Everything lands on one screen, the Daily Ops Brief. Success for the demo: within minutes an
interviewer sees a real problem found (Rahul's SIP bounce, Priya's pending IPO mandate, Amit's
margin shortfall), the exact maths behind it, a human approving the message, and the outcome
recorded the next day.

## Positioning

Rules do the maths, AI writes the words: every number in every draft comes from tested rule
functions and passes a grounding check before a human sees it; untrusted text is scanned for
prompt injection; nothing reaches a client without approval. It works fully offline with no API
key on deterministic synthetic data.

## Operating Context

- Shown on a laptop screen (desktop only, roughly 1280–1920 px wide), driven by the owner, often
  screen-shared or on a projector.
- The demo follows `docs/demo_script.md`: Daily Ops Brief → SIP bounce → Approval Queue facts
  panel → approve → Audit Log → IPO chase list → RMS shortfall maths → suspicious ticket →
  Advance one day → outcomes and KPI tiles.
- Simulated date: Monday 7 Dec 2026, 08:00 IST; an "Advance one day / to date" control moves time.

## Capabilities and Constraints

- Stack is fixed: Streamlit multipage app (`app/Home.py` router with `st.navigation`, pages in
  `app/pages/`), Python business logic in `opspilot/core` and `opspilot/modules` with no
  Streamlit imports. Redesign happens through Streamlit theming, CSS and custom HTML only.
- Ten modules (M1–M10) plus Daily Ops Brief, Approval Queue, Client 360, Audit Log, Rules &
  Settings, About. All logic, tests (214) and data must keep working.
- Indian number formatting (₹1,85,000; ₹6.2 lakh), IST times, masked PAN and phone everywhere.
- Severity scale: critical, high, warning, info; never conveyed by colour alone.
- Desktop/laptop only; no mobile layout required.

## Brand Commitments

- Name: OpsPilot. Demo broker: "Northstar Securities (fictional demo broker)". No real broker,
  AMC, bank or company names or branding.
- A visible banner on every page: "Demo project · synthetic data · not affiliated with any
  broker · not investment advice."
- No binding logo, colours or fonts (none exist).

## Evidence on Hand

Synthetic seed-42 data (500 clients, 50 partners, 12 fictional IPOs, 300 tickets), the named
demo fixtures in `opspilot/data_gen/fixtures.py`, evaluation report `docs/eval_support.md`,
demo script `docs/demo_script.md`. No real customers, testimonials or metrics exist; none may be
invented.

## Product Principles

1. Show the maths: every alert exposes the facts and calculation behind it.
2. Human in the loop is visible: approval is the central act, not a hidden step.
3. Legible in seconds: a stranger should understand any screen during a short demo.
4. Credible, not flashy: it must look like a tool a real ops desk would trust.
5. Honest about being synthetic: disclaimers stay visible; nothing is presented as real.
