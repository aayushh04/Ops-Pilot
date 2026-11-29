"""Layout, banner, role switcher, tables, KPI amount boxes and severity marks.

World: Cheque & Draft Security Print (.impeccable/surfaces/app-home-py.md). Navy security-ink
rail, cheque-paper ground, a fine guilloché rule on amount boxes and instruments only, figures in tabular mono,
one action colour, severity as glyph + word (never colour alone), approved drafts crossed
like an A/C PAYEE cheque.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from opspilot.core import audit, clock
from opspilot.core.db import db_is_initialised, session_factory
from opspilot.core.formatting import format_inr
from opspilot.core.roles import DEMO_USERS, DemoUser, get_user

BANNER = "Demo project · synthetic data · not affiliated with any broker · not investment advice."

SEVERITY_LABEL = {"critical": "Critical", "high": "High", "warning": "Warning", "info": "Info"}

# Guilloché: two interleaved sine strokes, as on cheque security borders.
_GUILLOCHE = (
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='8' "
    "viewBox='0 0 24 8'%3E%3Cpath d='M0 4 Q6 0 12 4 T24 4' fill='none' stroke='%239DBBA6' "
    "stroke-width='.9'/%3E%3Cpath d='M0 4 Q6 8 12 4 T24 4' fill='none' stroke='%23B9CFC0' "
    "stroke-width='.9'/%3E%3C/svg%3E\")"
)

CSS = """
<style>
:root{
  --ink:#15191E; --muted:#5B6670; --faint:#7A8590;
  --paper:#F4F7F2; --panel:#FFFFFF; --panel-2:#EDF2EC; --line:#D3DCD2; --line-2:#E4EAE3;
  --navy:#16325C; --navy-2:#1F3E6C; --action:#1D4E89; --action-h:#173F70;
  --critical:#B42318; --high:#B54708; --warning:#8A6100; --info:#475467; --ok:#1F6E4A;
  --mono:"JetBrains Mono",ui-monospace,monospace; --sans:"Public Sans",system-ui,sans-serif;
  --r:3px; --ease:cubic-bezier(.16,1,.3,1);
}
html,body,[class*="st-"]{font-variant-numeric:tabular-nums;}
::selection{background:#C9DCF2;color:var(--ink);}
*{scrollbar-width:thin;scrollbar-color:#B8C4B7 transparent;}
::-webkit-scrollbar{width:10px;height:10px;} ::-webkit-scrollbar-thumb{background:#C2CDC1;border-radius:6px;border:2px solid var(--paper);}
:focus-visible{outline:2px solid var(--action)!important;outline-offset:2px!important;}

/* Page frame */
[data-testid="stMainBlockContainer"]{padding-top:1.1rem;padding-bottom:3rem;max-width:1480px;}
[data-testid="stHeader"]{background:transparent;height:2.25rem;}
h1,h2,h3{letter-spacing:-0.012em;color:var(--ink);}

/* Demo banner: a quiet ruled strip, always present */
.op-banner{display:flex;align-items:center;gap:.55rem;margin:0 0 1.1rem;padding:.42rem .75rem;
  border:1px solid var(--line);background:var(--panel-2);color:#3D4852;font-size:.78rem;
  letter-spacing:.01em;border-radius:var(--r);}
.op-banner svg{flex:none;}

/* Page header */
.op-head{margin-bottom:.9rem;}
.op-head h1{font-size:1.75rem;font-weight:700;margin:0;padding:0;line-height:1.15;}
.op-head p{margin:.35rem 0 0;color:var(--muted);font-size:.9rem;max-width:72ch;}
.op-dateline{font-family:var(--mono);font-size:.78rem;color:var(--muted);letter-spacing:.04em;
  text-transform:uppercase;margin-top:.5rem;}

/* Severity: glyph + word, never colour alone */
.op-sev{display:inline-flex;align-items:center;gap:.32rem;font-size:.72rem;font-weight:700;
  letter-spacing:.06em;text-transform:uppercase;white-space:nowrap;vertical-align:middle;}
.op-sev svg{flex:none;}
.op-sev--critical{color:var(--critical);} .op-sev--high{color:var(--high);}
.op-sev--warning{color:var(--warning);} .op-sev--info{color:var(--info);}
.op-count{font-family:var(--mono);font-weight:600;color:var(--ink);margin-left:.15rem;}

/* Amount boxes (KPIs): guilloché appears here and on the instrument's top edge only */
.op-amounts{display:grid;gap:.75rem;margin:.25rem 0 1.25rem;}
.op-amount,[data-testid="stMetric"]{position:relative;background:var(--panel);border:1px solid var(--line);
  border-radius:var(--r);padding:1.05rem .95rem .8rem;overflow:hidden;}
.op-amount::before,[data-testid="stMetric"]::before{content:"";position:absolute;left:0;right:0;top:0;height:8px;
  background-image:GUILLOCHE;background-repeat:repeat-x;opacity:.95;}
.op-amount .lbl{font-size:.72rem;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--muted);}
.op-amount .val{font-family:var(--mono);font-size:1.55rem;font-weight:600;color:var(--ink);margin-top:.3rem;line-height:1.1;}
.op-amount .val.is-zero{color:#9AA5AE;}
.op-amount .val small{font-size:.95rem;color:var(--muted);font-weight:400;}
.op-amount .sub{font-size:.76rem;color:var(--muted);margin-top:.35rem;line-height:1.35;}
[data-testid="stMetricLabel"] p{font-size:.72rem!important;font-weight:700!important;letter-spacing:.07em;text-transform:uppercase;color:var(--muted)!important;}
[data-testid="stMetricValue"]{font-family:var(--mono);font-size:1.4rem!important;}
[data-testid="stMetricValue"] *,[data-testid="stMetricLabel"] *{white-space:normal!important;overflow:visible!important;text-overflow:clip!important;}

/* Desk sections: ruled ledgers of findings */
.op-desk-title{display:flex;align-items:center;gap:.9rem;flex-wrap:wrap;}
.op-desk-title h3{font-size:1.06rem;font-weight:700;margin:0;padding:0;line-height:2.5rem;}
[data-testid="stPageLink"]{margin:0;} [data-testid="stPageLink-NavLink"]{min-height:2.5rem;align-items:center;}
/* desk cards: the markdown block carries extra bottom spacing; drop the link onto the title's line */
[data-testid="stMainBlockContainer"] [data-testid="stColumn"] [data-testid="stPageLink"]{transform:translateY(8px);}
.op-desk-title .tags{display:flex;gap:.85rem;flex-wrap:wrap;}
.op-rows{margin:.45rem 0 0;border-top:1px solid var(--line-2);}
.op-row{display:grid;grid-template-columns:118px 1fr;gap:.9rem;align-items:baseline;padding:.52rem 0;
  border-bottom:1px solid var(--line-2);font-size:.92rem;line-height:1.45;}
.op-row:last-child{border-bottom:0;}
.op-row .txt{color:var(--ink);}
.op-row .nosev{color:var(--faint);font-size:.72rem;letter-spacing:.06em;text-transform:uppercase;font-weight:700;}

/* Instrument: a draft printed like a cheque leaf */
.op-instrument{position:relative;background:var(--panel);border:1px solid var(--line);border-radius:var(--r);
  padding:1.1rem 1.15rem 0;overflow:hidden;display:flex;flex-direction:column;}
.op-instrument .op-micr{margin-top:auto;}
.op-instruments{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem;align-items:stretch;margin:0 0 1.25rem;}
.op-section-head{margin:0 0 .75rem;font-size:1.06rem;font-weight:700;}
.op-instrument::before{content:"";position:absolute;left:0;right:0;top:0;height:8px;background-image:GUILLOCHE;background-repeat:repeat-x;}
.op-instrument .payee{display:flex;flex-wrap:wrap;justify-content:space-between;gap:.25rem 1rem;font-size:.78rem;color:var(--muted);
  letter-spacing:.04em;text-transform:uppercase;font-weight:700;margin-top:.15rem;}
.op-instrument .payee b{color:var(--ink);letter-spacing:.01em;text-transform:none;font-size:.95rem;white-space:nowrap;}
.op-instrument .payee span{white-space:nowrap;}
.op-instrument .body{font-size:.98rem;line-height:1.6;color:var(--ink);margin:.7rem 0 1rem;max-width:70ch;}
.op-micr{margin:0 -1.15rem;padding:.6rem 1.15rem .65rem;border-top:1px dashed #B9C6B8;background:#FBFCFA;
  font-family:var(--mono);font-size:.74rem;color:#2A3440;letter-spacing:.03em;}
.op-micr .clip{overflow:hidden;}  /* hides the separator of whichever item starts a line */
.op-micr .row{display:flex;flex-wrap:wrap;row-gap:.25rem;margin-left:calc(-.7rem - 1px);}
.op-micr span{padding:0 .7rem;border-left:1px solid #C8D3C7;white-space:nowrap;}
.op-micr i{font-style:normal;color:var(--faint);margin-right:.35rem;text-transform:uppercase;}
/* A/C PAYEE crossing on approved drafts: two parallel lines across the top-left corner,
   transparent between them, as on a crossed cheque. Stamped on once (200ms). */
.op-cross{position:absolute;top:20px;left:-36px;width:150px;transform:rotate(-30deg);text-align:center;
  border-top:1.5px solid var(--navy);border-bottom:1.5px solid var(--navy);padding:.16rem 0;color:var(--navy);
  font-size:.62rem;font-weight:700;letter-spacing:.12em;text-transform:uppercase;background:transparent;
  pointer-events:none;animation:op-stamp .2s var(--ease) both;}
@keyframes op-stamp{from{opacity:0;transform:rotate(-30deg) scale(1.08);}to{opacity:1;transform:rotate(-30deg) scale(1);}}
@media (prefers-reduced-motion:reduce){.op-cross{animation:none;}}
.op-instrument.is-crossed .payee{padding-left:6.75rem;}
.op-instrument.is-crossed .body{margin-top:1.35rem;}
.op-instrument.is-crossed .body{color:#3D4852;}

/* Facts table beside a draft */
.op-facts{width:100%;border-collapse:collapse;font-size:.86rem;}
.op-facts td{padding:.38rem .2rem;border-bottom:1px solid var(--line-2);vertical-align:top;}
.op-facts td:first-child{color:var(--muted);width:42%;}
.op-facts td:last-child{color:var(--ink);word-break:break-word;}
.op-facts td.fig{font-family:var(--mono);font-size:.82rem;}
.op-facts-head{margin:0 0 .5rem;font-size:1.06rem;font-weight:700;}
.op-review-title{display:flex;align-items:center;gap:.75rem;margin:0 0 .9rem;}
.op-review-title h3{font-size:1.06rem;font-weight:700;margin:0;padding:0;}

/* Untrusted source text (circulars, tickets): readable, scrollable, never an input */
.op-source{max-height:380px;overflow:auto;background:var(--panel);border:1px solid var(--line);border-radius:var(--r);
  padding:.8rem .95rem;font-size:.88rem;line-height:1.6;color:var(--ink);white-space:pre-wrap;}

/* Notices */
.op-warn{border:1px solid #E7B4AE;background:#FBEDEB;color:#8C1D13;padding:.65rem .8rem;border-radius:var(--r);font-size:.88rem;line-height:1.5;}
.op-note{border:1px solid var(--line);background:var(--panel-2);color:#3D4852;padding:.65rem .8rem;border-radius:var(--r);font-size:.88rem;}

/* SIP debit history: filled = paid, hollow ring = bounced */
.op-debits{display:inline-flex;align-items:center;gap:4px;vertical-align:middle;}
.op-dot{display:inline-block;width:11px;height:11px;border-radius:50%;}
.op-dot.ok{background:var(--ok);} .op-dot.fail{border:2px solid var(--critical);box-sizing:border-box;background:#fff;}
.op-debits-legend{font-family:var(--mono);font-size:.74rem;color:var(--muted);margin-left:.5rem;}

/* Controls: one button pair, step on hover, press on click */
[data-testid^="stBaseButton"]{font-weight:600;letter-spacing:.005em;transition:transform .16s var(--ease),background-color .16s var(--ease),box-shadow .16s var(--ease);}
[data-testid^="stBaseButton"]:hover:not(:disabled){transform:translateY(-1px);box-shadow:0 2px 6px rgba(21,25,30,.12);}
[data-testid^="stBaseButton"]:active:not(:disabled){transform:translateY(1px);box-shadow:none;}
[data-testid="stBaseButton-primary"]:hover:not(:disabled){background:var(--action-h);}
[data-testid="stPageLink-NavLink"]{transition:background-color .16s var(--ease);}
[data-testid="stTabs"] [role="tab"]{font-weight:600;}
[data-testid="stTabs"] [role="tab"][aria-selected="true"]{color:var(--action);}
[data-testid="stExpander"] details{background:var(--panel);}
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]){background:transparent;}
div[data-testid="stContainer"]{background:var(--panel);}

/* Sidebar: security-ink navy rail; mark, role and clock sit above the navigation */
[data-testid="stSidebarContent"]{display:flex;flex-direction:column;}
[data-testid="stSidebarHeader"]{order:-3;height:.5rem;min-height:.5rem;padding:0;}
[data-testid="stSidebarUserContent"]{order:-2;padding-top:.9rem;padding-bottom:.6rem;border-bottom:1px solid #2D4C7A;}
[data-testid="stSidebarNav"]{order:-1;padding-top:.4rem;}
[data-testid="stSidebar"] .op-mark{display:flex;align-items:center;gap:.6rem;margin:.1rem 0 1.1rem;}
[data-testid="stSidebar"] .op-mark b{font-size:1.18rem;letter-spacing:-.01em;color:#fff;}
[data-testid="stSidebar"] .op-mark small{display:block;font-size:.7rem;color:#A9BAD0;letter-spacing:.02em;margin-top:.05rem;}
[data-testid="stSidebar"] .op-clock{margin-top:.9rem;padding:.6rem .7rem;border:1px solid #2D4C7A;border-radius:var(--r);background:#13294C;}
[data-testid="stSidebar"] .op-clock span{display:block;font-size:.66rem;font-weight:700;letter-spacing:.09em;text-transform:uppercase;color:#A9BAD0;}
[data-testid="stSidebar"] .op-clock b{display:block;font-family:var(--mono);font-size:.86rem;color:#fff;letter-spacing:.03em;margin-top:.2rem;font-weight:600;}
[data-testid="stSidebarNavSeparator"]{border-color:#2D4C7A;}
[data-testid="stSidebarNav"] [data-testid="stNavSectionHeader"]{color:#A9BAD0;font-size:.7rem;letter-spacing:.09em;text-transform:uppercase;font-weight:700;}
</style>
""".replace("GUILLOCHE", _GUILLOCHE)

_SEV_GLYPH = {
    # filled diamond / filled circle / half circle / hollow circle
    "critical": '<svg width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><path d="M6 .8 11.2 6 6 11.2.8 6Z" fill="currentColor"/></svg>',
    "high": '<svg width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="5" fill="currentColor"/></svg>',
    "warning": '<svg width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="4.6" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M6 1.4a4.6 4.6 0 0 1 0 9.2Z" fill="currentColor"/></svg>',
    "info": '<svg width="11" height="11" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="4.4" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>',
}

_MARK = (
    '<svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true">'
    '<rect x=".75" y=".75" width="28.5" height="28.5" rx="3" fill="none" stroke="#9CC3F5" stroke-width="1.5"/>'
    '<path d="M5 22 22 5M9 26 26 9" stroke="#fff" stroke-width="2.2"/></svg>'
)
_SHIELD = (
    '<svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.2 2.5 3.4v4.1c0 3.4 2.3 6 '
    '5.5 7.3 3.2-1.3 5.5-3.9 5.5-7.3V3.4Z" fill="none" stroke="#5B6670" stroke-width="1.4"/>'
    '<path d="M8 5v3.4M8 10.6v.2" stroke="#5B6670" stroke-width="1.5" stroke-linecap="round"/></svg>'
)


def esc(v: Any) -> str:
    return html.escape("" if v is None else str(v))


@contextmanager
def db() -> Iterator[Session]:
    """One short transaction per block; commits on success."""
    s = session_factory()()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def bootstrap_database() -> None:
    """First start (e.g. Streamlit Community Cloud): build the seed-42 demo and run 7 Dec."""
    import os  # noqa: PLC0415

    if os.environ.get("OPSPILOT_AUTO_GENERATE", "1") != "1":
        st.error("No database yet. Generate it with:\n\n"
                 "`python -m opspilot.data_gen.generate --seed 42 --clients 500`")
        st.stop()
    from opspilot.data_gen.generate import generate  # noqa: PLC0415
    from opspilot.jobs.run_daily import run_for_date  # noqa: PLC0415

    with st.spinner("First start: generating the synthetic demo broker (seed 42) and running the "
                    "daily job for 7 Dec 2026. This takes about 30 seconds…"):
        generate(42, 500)
        with db() as s:
            run_for_date(s, clock.get_today(s))
    st.rerun()


def current_user() -> DemoUser:
    return get_user(st.session_state.get("role", "admin"))


def sim_dateline(today: date, now: datetime) -> str:
    return f"{today:%a %d %b %Y} · {now:%H:%M}".upper()


def render_chrome() -> DemoUser:
    """Banner + navy rail (mark, role switcher, simulated clock). Called once per run."""
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(f'<div class="op-banner">{_SHIELD}<span>{BANNER}</span></div>', unsafe_allow_html=True)
    if not db_is_initialised():
        bootstrap_database()

    roles = [u.role for u in DEMO_USERS]
    labels = {u.role: f"{u.name} · {u.role_label}" for u in DEMO_USERS}
    if "role" not in st.session_state:
        st.session_state.role = "admin"
    with st.sidebar:
        st.markdown(f'<div class="op-mark">{_MARK}<div><b>OpsPilot</b>'
                    '<small>Northstar Securities · fictional demo broker</small></div></div>',
                    unsafe_allow_html=True)
        new_role = st.selectbox("Signed in as (demo)", roles, index=roles.index(st.session_state.role),
                                format_func=lambda r: labels[r], key="role_select")
        if new_role != st.session_state.role:
            before = st.session_state.role
            st.session_state.role = new_role
            with db() as s:
                audit.log(s, "role_switched", get_user(new_role), "session", None,
                          before={"role": before}, after={"role": new_role})
            st.rerun()
        with db() as s:
            today = clock.get_today(s)
            now = clock.sim_now(s)
        st.markdown(f'<div class="op-clock"><span>Simulated date · IST</span><b>{sim_dateline(today, now)}</b></div>',
                    unsafe_allow_html=True)
    return current_user()


def page_header(title: str, subtitle: str | None = None, dateline: str | None = None) -> None:
    sub = f"<p>{esc(subtitle)}</p>" if subtitle else ""
    dl = f'<div class="op-dateline">{esc(dateline)}</div>' if dateline else ""
    st.markdown(f'<div class="op-head"><h1>{esc(title)}</h1>{sub}{dl}</div>', unsafe_allow_html=True)


def badge(severity: str | None, count: int | None = None) -> str:
    """Severity mark: glyph + word (+ optional count)."""
    if not severity:
        return ""
    sev = severity if severity in _SEV_GLYPH else "info"
    n = f'<span class="op-count">{count}</span>' if count is not None else ""
    return (f'<span class="op-sev op-sev--{sev}">{_SEV_GLYPH[sev]}'
            f'{SEVERITY_LABEL.get(sev, sev.title())}{n}</span>')


def amount_boxes(items: list[tuple[str, str, str | None]], columns: int | None = None) -> None:
    """KPI row: (label, value, sub-line). Values are set in tabular mono."""
    n = columns or len(items)
    boxes = "".join(
        f'<div class="op-amount"><div class="lbl">{esc(lbl)}</div>'
        f'<div class="val{" is-zero" if re.sub(r"<[^>]+>|[^0-9]", "", val).strip("0") == "" else ""}">{val}</div>'
        + (f'<div class="sub">{esc(sub)}</div>' if sub else "") + "</div>"
        for lbl, val, sub in items)
    st.markdown(f'<div class="op-amounts" style="grid-template-columns:repeat({n},minmax(0,1fr))">{boxes}</div>',
                unsafe_allow_html=True)


def ledger_rows(lines: list[tuple[str | None, str]]) -> str:
    """Ruled finding rows: (severity or None, text)."""
    out = []
    for sev, text in lines:
        mark = badge(sev) if sev else '<span class="nosev">Note</span>'
        out.append(f'<div class="op-row"><div>{mark}</div><div class="txt">{esc(text)}</div></div>')
    return f'<div class="op-rows">{"".join(out)}</div>'


MONEY_KEYS = {"amount", "required", "usable", "cash", "collateral", "shortfall", "penalty", "gst",
              "penalty_total", "penalty_if_continues", "realised_ltcg", "exemption", "headroom",
              "unrealised_lt_gain", "harvestable", "contract_value", "mtm_loss", "ledger_balance",
              "issue_price", "amount_debited", "last_payin_amount", "payout_amount", "sip_amount",
              "last_month_brokerage", "nps_minimum", "nps_shortfall"}
ID_KEYS = ("client_id", "app_id", "sip_id", "payout_id", "ticket_id", "trade_id", "request_id",
           "complaint_id", "partner_id", "circular_id", "instrument")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _fact_value(v: Any, key: str = "") -> str:
    """Facts as people read them: money in Indian format, dates as 07 Dec 2026."""
    if isinstance(v, list):
        return ", ".join(_fact_value(x) for x in v) or "—"
    if isinstance(v, dict):
        return "; ".join(f"{k}: {_fact_value(x, k)}" for k, x in v.items())
    if isinstance(v, bool):
        return "yes" if v else "no"
    if v in (None, ""):
        return "—"
    if key in MONEY_KEYS:
        try:
            return format_inr(v)
        except Exception:
            return str(v)
    if isinstance(v, str) and _ISO.match(v):
        try:
            d = datetime.fromisoformat(v)
            return f"{d:%d %b %Y}" + (f", {d:%H:%M}" if "T" in v or " " in v else "")
        except ValueError:
            return v
    return str(v)


def _is_figure(key: str, v: Any) -> bool:
    """Mono only for figures, dates and codes; names and prose stay in the sans."""
    if key in MONEY_KEYS or key in ID_KEYS or key.endswith("_id"):
        return True
    if isinstance(v, bool):
        return False
    if isinstance(v, int | float | Decimal):
        return True
    return isinstance(v, str) and bool(_ISO.match(v) or re.fullmatch(r"[\d.,:%-]+", v))


def humanize(key: str) -> str:
    return key.replace("_", " ").capitalize()


def micr_band(facts: dict[str, Any], keys: list[str] | None = None) -> str:
    """The signature move: a draft's codes and figures printed as a cheque's MICR line.

    Only IDs and figures go on the band (at most five); the full facts stay in the table.
    """
    if keys is None:
        ids = [k for k in ID_KEYS if k in facts]
        figs = [k for k, v in facts.items() if k not in ids and k in MONEY_KEYS]
        rest = [k for k, v in facts.items() if k not in ids and k not in figs
                and isinstance(v, int | float) and not isinstance(v, bool)]
        keys = (ids[:2] + figs[:2] + rest[:1])[:5]
    parts = "".join(f"<span><i>{esc(k.replace('_', ' '))}</i>{esc(_fact_value(facts[k], k))}</span>"
                    for k in keys if k in facts)
    return f'<div class="op-micr"><div class="clip"><div class="row">{parts}</div></div></div>'


def instrument(body: str, payee: str, meta: str, facts: dict[str, Any],
               crossed_by: str | None = None) -> str:
    """A draft printed as a cheque leaf; crossed A/C PAYEE once a human approved it."""
    cross = '<div class="op-cross" aria-label="Crossed A/C payee: approved">A/C Payee</div>' if crossed_by else ""
    if crossed_by:
        meta = f"{meta} · approved by {crossed_by}"
    cls = "op-instrument is-crossed" if crossed_by else "op-instrument"
    return (f'<div class="{cls}">{cross}<div class="payee"><span>Pay <b>{esc(payee)}</b></span>'
            f'<span>{esc(meta)}</span></div><div class="body">{esc(body)}</div>{micr_band(facts)}</div>')


def facts_table(facts: dict[str, Any]) -> str:
    rows = "".join(f'<tr><td>{esc(humanize(k))}</td><td class="{"fig" if _is_figure(k, v) else "txt"}">'
                   f"{esc(_fact_value(v, k))}</td></tr>" for k, v in facts.items())
    return f'<table class="op-facts">{rows}</table>'


def debit_dots(debits: list[tuple[date, str, str | None]]) -> str:
    """SIP debit history: filled dot = paid, hollow red ring = bounced; months spelled out."""
    parts = []
    for d, status, reason in debits:
        cls = "ok" if status == "success" else "fail"
        tip = f"{d:%b %Y}: {'paid' if status == 'success' else 'failed'}" + (f" ({reason})" if reason else "")
        parts.append(f'<span class="op-dot {cls}" title="{esc(tip)}" role="img" aria-label="{esc(tip)}"></span>')
    text = " ".join(f"{d:%b} {'paid' if s == 'success' else 'FAILED'}" for d, s, _ in debits[-4:])
    return f'<span class="op-debits">{"".join(parts)}</span><span class="op-debits-legend">{esc(text)}</span>'


def _fmt_cell_datetime(v: Any) -> Any:
    """Datetime cells as text; missing values (None, NaT, '') as an em dash."""
    if v is None or v == "" or (not isinstance(v, str) and pd.isna(v)):
        return "—"
    return v.strftime("%d %b %Y %H:%M") if isinstance(v, datetime) else v


def to_frame(rows: list[dict[str, Any]], money_cols: tuple[str, ...] = ()) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    for col in df.columns:
        if col in money_cols:
            df[col] = df[col].map(lambda v: format_inr(v) if v is not None else "—")
        elif df[col].map(lambda v: isinstance(v, datetime)).any():
            df[col] = df[col].map(_fmt_cell_datetime)
        elif df[col].map(lambda v: isinstance(v, date)).any():
            df[col] = df[col].map(lambda v: f"{v:%d %b %Y}" if isinstance(v, date) else ("—" if v is None else v))
        elif df[col].map(lambda v: isinstance(v, Decimal)).any():
            df[col] = df[col].map(lambda v: float(v) if isinstance(v, Decimal) else v)
    return df


def data_table(rows: list[dict[str, Any]] | pd.DataFrame, key: str,
               money_cols: tuple[str, ...] = (), empty: str = "Nothing to show.",
               height: int | None = None) -> None:
    """Searchable, sortable table with CSV download. Money columns use Indian format."""
    df = rows if isinstance(rows, pd.DataFrame) else to_frame(rows, money_cols)
    if df.empty:
        st.markdown(f'<div class="op-note">{esc(empty)}</div>', unsafe_allow_html=True)
        return
    c1, c2 = st.columns([5, 1])
    query = c1.text_input("Filter rows", key=f"{key}_q", placeholder="Filter rows by any value",
                          label_visibility="collapsed", icon=":material/search:")
    if query:
        mask = df.astype(str).apply(lambda col: col.str.contains(query, case=False, regex=False))
        df = df[mask.any(axis=1)]
    c2.download_button("Download CSV", df.to_csv(index=False).encode("utf-8"), file_name=f"{key}.csv",
                       mime="text/csv", key=f"{key}_dl", width="stretch", icon=":material/download:")
    st.dataframe(df, width="stretch", hide_index=True, height=height or "auto")
    st.caption(f"{len(df):,} rows")


def kpi(col: Any, label: str, value: str, help_text: str | None = None) -> None:
    col.metric(label, value, help=help_text)


def no_access(what: str) -> None:
    st.warning(f"Your role cannot view {what}. Switch role in the sidebar (demo).")
    st.stop()
