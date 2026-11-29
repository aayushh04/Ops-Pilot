"""Client statement PDF: holdings, ledger, realised P&L and an indicative capital-gains
statement for the tax year. Labelled "indicative, not tax advice"."""

from __future__ import annotations

import io
import zipfile
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from opspilot.core.client360 import ledger_balance
from opspilot.core.config import rule
from opspilot.core.formatting import format_date, format_inr, mask_pan
from opspilot.core.models import Client, Holding, LedgerEntry
from opspilot.core.portfolio import build_portfolio
from opspilot.core.rules import tax
from opspilot.modules.back_office import capital_gains


def rs(v) -> str:  # noqa: ANN001
    return "Rs " + format_inr(v, symbol=False)


def _t(data: list[list], widths: list[float]) -> Table:
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
    ]))
    return t


def build_statement(session: Session, client_id: str, today: date) -> bytes:
    c = session.execute(select(Client).where(Client.client_id == client_id)).scalar_one()
    ss = getSampleStyleSheet()
    small = ss["BodyText"].clone("s", fontSize=7.5, leading=9, textColor=colors.HexColor("#475569"))
    fy_start = tax.tax_year_start(today)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=f"Statement {client_id}")
    el = [Paragraph(rule("app.demo_broker_name"), small),
          Paragraph(f"Client statement: {c.name} ({c.client_id})", ss["Title"]),
          Paragraph(f"PAN {mask_pan(c.pan)} · tax year {tax.tax_year_label(today)} · as of "
                    f"{format_date(today)} · synthetic demo data", small),
          Paragraph(f"Ledger balance: {rs(ledger_balance(session, client_id, today))}", ss["Heading4"])]

    hold = session.execute(select(Holding).where(Holding.client_id == client_id)).scalars().all()
    if hold:
        rows = [["Symbol", "Qty", "Avg cost", "LTP", "Value"]] + [
            [h.symbol, h.qty, rs(h.avg_cost), rs(h.ltp), rs(h.ltp * h.qty)] for h in hold]
        el += [Paragraph("Equity holdings", ss["Heading3"]), _t(rows, [40 * mm, 20 * mm, 35 * mm, 35 * mm, 40 * mm])]
    p = build_portfolio(session, client_id, today)
    if p.positions:
        rows = [["Mutual fund scheme", "Units", "Cost", "Value"]] + [
            [Paragraph(x.name, small), str(x.units), rs(x.cost), rs(x.value)] for x in p.positions]
        el += [Paragraph("Mutual fund holdings", ss["Heading3"]),
               _t(rows, [90 * mm, 25 * mm, 32 * mm, 33 * mm])]

    led = session.execute(select(LedgerEntry).where(
        LedgerEntry.client_id == client_id, LedgerEntry.date >= fy_start, LedgerEntry.date <= today)
        .order_by(LedgerEntry.date, LedgerEntry.entry_id)).scalars().all()
    rows = [["Date", "Type", "Narration", "Amount", "Balance"]] + [
        [format_date(e.date), e.type, Paragraph(e.narration, small), rs(e.amount), rs(e.running_balance)]
        for e in led[-60:]]
    el += [Paragraph("Ledger (this tax year, latest 60 entries)", ss["Heading3"]),
           _t(rows, [22 * mm, 20 * mm, 78 * mm, 30 * mm, 30 * mm])]

    cg = capital_gains(session, client_id, today)
    el.append(Paragraph(f"Capital gains statement, tax year {cg.tax_year} (indicative)", ss["Heading3"]))
    if cg.rows:
        rows = [["Scheme", "Bought", "Sold", "Units", "Gain", "Type"]] + [
            [Paragraph(x["Scheme"], small), format_date(x["Bought"]), format_date(x["Sold"]),
             str(x["Units"]), rs(x["Gain"]), Paragraph(x["Type"], small)] for x in cg.rows]
        el.append(_t(rows, [62 * mm, 20 * mm, 20 * mm, 18 * mm, 25 * mm, 37 * mm]))
    else:
        el.append(Paragraph("No mutual fund units sold this tax year.", small))
    t = cg.equity_tax
    summ = [["Equity STCG", "Equity LTCG", "LTCG exempt", "LTCG taxable", "Indicative equity tax incl. cess",
             "Debt/hybrid gains"],
            [rs(t.stcg), rs(t.ltcg), rs(t.ltcg_exempt), rs(t.ltcg_taxable), rs(t.total), rs(cg.debt_gains)]]
    el += [Spacer(1, 3 * mm), _t(summ, [28 * mm, 28 * mm, 28 * mm, 28 * mm, 40 * mm, 30 * mm]),
           Paragraph("Equity STCG at 20%, LTCG at 12.5% above Rs 1,25,000 per year, plus 4% cess. Debt "
                     "and hybrid fund gains are taxed at your slab rate. FIFO matching. Indicative only, "
                     "not tax advice; share trades are not included in this demo.", small)]
    doc.build(el)
    return buf.getvalue()


def bulk_statements_zip(session: Session, client_ids: list[str], today: date) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for cid in client_ids:
            z.writestr(f"statement_{cid}_{today.isoformat()}.pdf", build_statement(session, cid, today))
    return buf.getvalue()

