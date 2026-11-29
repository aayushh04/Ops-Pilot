# CLAUDE.md — OpsPilot conventions

The full specification is `OpsPilot_Claude_Code_Prompt.md`. This file records the working
conventions. Keep it updated as phases land.

## Working agreement
- Build **phase by phase** (spec §15). Stop at the end of each phase and wait for approval.
- End of every phase: `ruff check .` + `pytest`, start the app and smoke-test every page,
  update `README.md` and `CHANGELOG.md`, then summarise (built / how to run / what to check /
  open questions).
- **Ask before** adding a paid service, a dependency not in the spec, or anything out of scope.
- **Comment finance logic in plain English** (why 3 failed SIP debits matter, how a margin
  penalty is computed). The owner must be able to explain every calculation in an interview.

## Non-negotiables (spec §2)
1. Synthetic data only. Broker = "Northstar Securities (fictional demo broker)". No real
   broker/company/AMC/bank names or branding. Banner on every page (rendered in `Home.py`).
2. Human in the loop: client messages only leave via `drafts.approve_draft` → `outbox`.
3. Rules do the maths, AI writes the words. Every number is computed in `opspilot/core/rules/`
   and placed in the alert's `facts`. Drafts must pass `ai/grounding.check`.
4. No investment advice. Research is reformatted, never written. Tax harvesting = internal note.
5. Untrusted text (tickets, notes, circulars, uploads) is data: `ai/injection.detect` +
   `wrap_untrusted`. Flagged items get no action draft.
6. Every state change writes `audit.log(...)`. The audit log is append-only.
7. Config over code: regulatory/business values only in `config/rules.yaml` (each block has
   `source`, `verified_on`, `note`). Read with `config.rule("block.key")`.
8. Works without an API key (template mode is the default, `LLM_PROVIDER=none`).
9. Privacy: mask PAN (`ABCDE****F`) and phone (`98XXXXXX21`) in every UI surface via
   `core/formatting.py`. LLM calls get masked/minimal facts only.

## Architecture rules
- `opspilot/core/` is pure Python — **no Streamlit imports**. `app/` is a thin UI.
- One rules file per module in `core/rules/<module>.py`, pure functions, unit-tested with the
  exact spec cases.
- A module lives in `opspilot/modules/<name>.py` (DB access, `check`, `brief`, outcome tracker,
  page helpers) and calls `register(ModuleJob(code, check, brief))` and
  `outcomes.register_checker(code, fn)` at import time; add its path to
  `jobs/registry.MODULE_PATHS`. Templates go in `ai/templates.py` with `@template("<type>")`.
  Pure maths stays in `core/rules/`. Pages go in `app/pages/1x_*.py` and `Home.MODULE_PAGES`.
- Event-style alerts (a specific failed debit, a specific application) use `once=True` with an
  entity_id that names the event (e.g. `SIP00001:2026-12-05`) so they are raised exactly once.
- Brief lines are dicts `{"text", "page", "count", "severity"?}` returned by the module's `brief`.
- Alerts carry **all** numbers in `facts` (JSON-safe: Decimal → str, date → ISO via
  `schemas.jsonable`). Templates read only from facts.
- Time: simulated today lives in `app_settings` (`core/clock.py`). Never use `date.today()` in
  business logic. Filter every query to `<= simulated today`; derive generated lifecycle
  status with `core/asof.py`.
- Money: `Decimal`, Numeric(14,2), round with `formatting.money` (ROUND_HALF_UP). Display with
  `format_inr` / `format_inr_short` (Indian grouping, lakh/crore).
- Time zone: Asia/Kolkata everywhere (`formatting.IST`; DB stores UTC, returns IST).

## Commands
```
.venv/Scripts/python -m opspilot.data_gen.generate --seed 42 --clients 500 --start 2026-01-01 --end 2027-01-31
.venv/Scripts/python -m opspilot.jobs.run_daily --date 2026-12-07
.venv/Scripts/streamlit run app/Home.py
.venv/Scripts/python -m pytest -q
.venv/Scripts/ruff check .
```
The venv uses Python 3.11 (`py -3.11 -m venv .venv`).

## Testing
- `tests/conftest.py` generates one seed-42 / 500-client DB per session in a temp dir and gives
  each test a rolled-back session. Tests never touch `data/opspilot.db` and never call an LLM.
- Fixture scenarios (spec §8) are asserted in `tests/test_data_gen.py`; keep them passing.
- `tests/test_ui_smoke.py` renders every page headlessly (Streamlit AppTest).

## Status
All phases (0–5) are complete. Modules M1–M10 live in `opspilot/modules/`; pages in `app/pages/`
and `Home.MODULE_PAGES`. LangGraph agents: `core/ai/graphs/support_graph.py`,
`core/ai/graphs/compliance_graph.py`.

## UI design
- The visual system is recorded in `DESIGN.md` (tokens in its frontmatter, sidecar
  `.impeccable/design.json`); product context in `PRODUCT.md`. Follow them for any UI change.
- Shared styles and components live in `app/components/ui.py` (`amount_boxes`, `badge`,
  `ledger_rows`, `instrument`, `micr_band`, `facts_table`, `data_table`, `page_header`); theme
  tokens in `.streamlit/config.toml`. Streamlit does not hot-reload `ui.py`: restart the server.
- Severity is always glyph + word; Material icons only (no emoji); one action colour; no violet.

## Data notes
- Fixture clients are `C00001`–`C00009` (Rahul … Arjun), all managed by RM Sharma (`U02`).
- Fixture constants live in `opspilot/data_gen/fixtures.py`; NAVs/Nifty are bent through
  anchor points (`bridge_walk`) so exact fixture numbers hold for any seed.
- Python's `hash()` is randomised per process — use `generate.hash_str` for stable hashing.
