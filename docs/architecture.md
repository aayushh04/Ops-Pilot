# Architecture

## Layers

| Layer | Where | Rule |
| --- | --- | --- |
| UI | `app/` | Thin Streamlit. `Home.py` renders the banner and role switcher once, then routes with `st.navigation` to the pages the role may see. |
| Business logic | `opspilot/core/` | Pure Python, no Streamlit. Unit-testable. |
| Rules | `opspilot/core/rules/` | One file per module, pure functions, values from `config/rules.yaml`. |
| AI | `opspilot/core/ai/` | Provider abstraction, templates, grounding check, injection detection. |
| Jobs | `opspilot/jobs/` | `run_daily` + registry of module checks. |
| Data | `opspilot/data_gen/` | Deterministic synthetic broker + fixtures. |

## Alert → draft → approval

1. A module check returns `AlertIn(module, alert_type, severity, entity, client, title, facts)`.
   `facts` contains every number a message may use.
2. `alerts.raise_alerts` stores it once per (module, type, entity, date).
3. `drafts.create_draft` renders the template for `alert_type`. In LLM mode the model may
   rewrite the wording; its text must pass `grounding.check(text, facts)` or it is discarded.
   Every attempt is kept in `drafts.generation_log`.
4. A user whose role may approve the module (RMs: own clients only) approves, edits or rejects.
   Approval writes the message to `outbox` (simulated send). Every step is audited.
5. After the date advances, outcome checkers record `outcomes` and close alerts.

## Time model

The generator writes events through the end date (Jan 2027). Simulated today (default
2026-12-07, 08:00 IST) is stored in `app_settings`. Queries filter to `<= today`; generated
lifecycle status (IPO mandates, payouts, SIP state) is derived from timestamps in `core/asof.py`,
so any simulated date shows a consistent picture.

## Synthetic data simplifications

- The ledger tracks funds (pay-ins, payouts, brokerage, DP charges, F&O MTM, running-account
  settlement), not the cash legs of equity trades. Debits never push a balance negative except
  for a small "debit balance" group (used by closure checks).
- Holdings are one snapshot at the default simulated date.
- F&O positions and margin snapshots cover 2 Nov 2026 – 31 Jan 2027 (the demo window). Margin
  is ~11.4% of contract value for Nifty futures and 18% for stock futures; shortfalls occur on a
  few % of client-days, clustered.
- MF NAVs are business-day random walks from Jan 2023 (needed for 3-year ELSS lock-ins and
  long-term gains). Direct-plan NAVs grow faster by the TER gap.
- Fixture numbers are exact for any seed: NAV and Nifty paths are bent through anchor values
  (`bridge_walk`), and Lucknow Wealth Point's November brokerage is rescaled to ₹1,20,000.
- Exchange holidays: a small demo list in `rules.yaml` (`market.holidays`).

## Modules and agents

Each module in `opspilot/modules/` registers a `ModuleJob(code, check, brief)` and, where it has
outcomes, an outcome checker. The daily job runs: outcomes for earlier alerts → every check →
drafts for new alerts that have a template → brief payload.

- `support_graph` (M6): `classify → injection_check →(flagged: END)→ retrieve (+client facts) →
  draft → grounding`. Template mode is deterministic; LLM mode adds a fixed-label classifier.
- `compliance_graph` (M9): `injection_scan → extract → validate`. Human review and task
  creation happen on the page; config keys are only suggested.

Hooks: `drafts.register_on_sent(alert_type, fn)` lets a module react when an approved draft is
sent (support marks the ticket replied).

## Deployment

On first start without a database the UI generates the seed-42 demo (`bootstrap_database`).
`run_daily --advance` (used by `.github/workflows/daily.yml`) moves the simulated date forward
one day on a hosted Postgres.
