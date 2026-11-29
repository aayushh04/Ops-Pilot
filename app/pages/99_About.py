"""About OpsPilot: what it is, how it works, principles and disclaimers."""

from __future__ import annotations

import components  # noqa: F401
import streamlit as st
from components.ui import page_header

page_header("About OpsPilot")
st.markdown(
    """
**OpsPilot does a broker's daily checking work automatically, so staff spend their time
helping clients instead of digging through reports.**

It runs against **Northstar Securities**, a *fictional* full-service Indian broker, using
synthetic data only.

### The five-step flow
1. **Collect** – read the day's data (SIP debits, margin snapshots, IPO mandates, tickets…)
2. **Check** – apply tested, deterministic rules from `config/rules.yaml`
3. **Draft** – write a message from the alert's facts (template, or optional LLM wording)
4. **Approve** – a human with the right role approves, edits or rejects
5. **Track** – record what happened next (SIP saved, shortfall resolved…)
"""
)
st.graphviz_chart(
    """
digraph G {
  rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#f8fafc", fontname="Helvetica"];
  data [label="Synthetic data\\n(SQLite / Postgres)"];
  rules [label="Rule functions\\nopspilot/core/rules"];
  alerts [label="Alerts\\n(facts dict)"];
  draft [label="Draft\\ntemplate | LLM"];
  ground [label="Grounding check\\n+ injection scan", fillcolor="#fff7ed"];
  queue [label="Approval Queue\\n(human)", fillcolor="#ecfdf5"];
  outbox [label="Simulated outbox"];
  outcomes [label="Outcomes\\n+ KPI tiles"];
  audit [label="Audit log", fillcolor="#eef2ff"];
  data -> rules -> alerts -> draft -> ground -> queue -> outbox -> outcomes;
  queue -> audit; draft -> audit; outcomes -> audit;
}
"""
)
st.markdown(
    """
### Principles
- **Synthetic data only**; the broker, companies, funds and people are fictional.
- **Human in the loop**: nothing client-facing leaves the approval queue unapproved; sending is
  simulated.
- **Rules do the maths, AI writes the words**: every number is computed by tested Python, and a
  grounding check blocks any draft with a number or date not in its facts.
- **No investment advice**: no buy/sell/hold calls, targets or fund recommendations are generated.
- **Untrusted text is data**: tickets, notes and circulars are scanned for prompt injection.
- **Everything is auditable**; **config over code**; **works without an API key**;
  **privacy by default** (masked PAN and phone).

### Disclaimers
Demo project · synthetic data · not affiliated with any broker · not investment advice. Rule
values are demo values and must be verified against current SEBI, exchange and AMC rules.
"""
)
