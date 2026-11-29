"""Partner monthly statement PDF."""

from __future__ import annotations

import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

from opspilot.core.config import rule
from opspilot.core.formatting import format_date, format_inr


def rs(v) -> str:  # noqa: ANN001
    return "Rs " + format_inr(v, symbol=False)


def build_partner_statement(st, today: date) -> bytes:  # noqa: ANN001
    from opspilot.modules.partners import prev_month  # noqa: PLC0415

    month = prev_month(today)
    p = st.last_month_payout(today)
    ss = getSampleStyleSheet()
    small = ss["BodyText"].clone("s", fontSize=8, textColor=colors.HexColor("#475569"))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm)
    t = Table([["Item", "Amount"], [f"Gross brokerage, {month:%B %Y}", rs(p.gross_brokerage)],
               [f"Revenue share ({p.share_pct}%)", rs(p.share_amount)], [f"TDS ({p.tds_pct}%)", "-" + rs(p.tds)],
               ["Net payout", rs(p.net)]], colWidths=[110 * mm, 50 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                           ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                           ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                           ("ALIGN", (1, 1), (1, -1), "RIGHT")]))
    stats = Table([["Clients", "Active", "New (YTD)", "MF AUM", "SIP book / month"],
                   [len(st.clients), st.active_clients, st.new_clients_ytd, rs(st.mf_aum), rs(st.sip_book)]])
    stats.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0"))]))
    doc.build([Paragraph(rule("app.demo_broker_name"), small),
               Paragraph(f"Partner statement: {st.partner.name} ({st.partner.partner_id})", ss["Title"]),
               Paragraph(f"{month:%B %Y} · generated {format_date(today)} · synthetic demo data", small),
               t, Paragraph("Business summary", ss["Heading3"]), stats,
               Paragraph("TDS is deducted on commission and reflected in Form 16A. Demo values.", small)])
    return buf.getvalue()
