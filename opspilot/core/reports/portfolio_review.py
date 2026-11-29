"""Portfolio review PDF (reportlab). Factual summary only: no recommendations.

Built-in PDF fonts have no ₹ glyph, so amounts are printed as "Rs 1,85,000".
"""

from __future__ import annotations

from io import BytesIO

from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from opspilot.core.config import rule
from opspilot.core.formatting import format_date, format_inr
from opspilot.core.portfolio import Portfolio

PALETTE = [colors.HexColor(c) for c in ("#1d4ed8", "#16a34a", "#f59e0b", "#9333ea", "#0891b2",
                                        "#dc2626", "#64748b", "#ca8a04", "#db2777", "#0d9488")]


def rs(v) -> str:  # noqa: ANN001
    return "Rs " + format_inr(v, symbol=False)


def _table(data: list[list[str]], widths: list[float]) -> Table:
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
    ]))
    return t


def _pies(charts: list[tuple[str, dict[str, float]]]) -> Drawing:
    """Small pie charts side by side, each with a legend of percentages."""
    d = Drawing(180 * mm, 48 * mm)
    for n, (title, alloc) in enumerate(charts):
        x0 = n * 90 * mm
        pie = Pie()
        pie.x, pie.y, pie.width, pie.height = x0 + 2 * mm, 4 * mm, 34 * mm, 34 * mm
        labels = list(alloc)
        pie.data = [alloc[k] for k in labels] or [1]
        pie.labels = None
        for i in range(len(pie.data)):
            pie.slices[i].fillColor = PALETTE[i % len(PALETTE)]
        d.add(pie)
        d.add(String(x0 + 40 * mm, 40 * mm, title, fontName="Helvetica-Bold", fontSize=9))
        total = sum(alloc.values()) or 1
        for i, k in enumerate(labels[:8]):
            d.add(String(x0 + 40 * mm, 34 * mm - i * 4.2 * mm,
                         f"{k.replace('_', ' ').title()}: {alloc[k] / total * 100:.1f}%",
                         fontName="Helvetica", fontSize=8, fillColor=PALETTE[i % len(PALETTE)]))
    return d


def build_pdf(p: Portfolio) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm,
                            title=f"Portfolio review - {p.client_name}")
    ss = getSampleStyleSheet()
    small = ss["BodyText"].clone("small", fontSize=7.5, leading=9, textColor=colors.HexColor("#475569"))
    el = [
        Paragraph(f"{rule('app.demo_broker_name')}", small),
        Paragraph(f"Mutual fund portfolio review: {p.client_name} ({p.client_id})", ss["Title"]),
        Paragraph(f"As of {format_date(p.as_of)}. Synthetic demo data. Factual summary only; "
                  "not investment advice.", small),
        Spacer(1, 4 * mm),
    ]
    summary = [["Invested (cost of units held)", "Current value", "Gain", "Absolute return", "XIRR"],
               [rs(p.invested), rs(p.value), rs(p.gain),
                f"{p.abs_return_pct}%" if p.abs_return_pct is not None else "-",
                f"{p.xirr_pct}%" if p.xirr_pct is not None else "-"]]
    el += [_table(summary, [45 * mm, 35 * mm, 30 * mm, 35 * mm, 35 * mm]), Spacer(1, 5 * mm)]

    rows = [["Scheme", "Category", "Units", "NAV", "Cost", "Value", "Return"]]
    for x in p.positions:
        rows.append([Paragraph(x.name, small), x.category.replace("_", " "), str(x.units),
                     f"{x.nav:.4f}", rs(x.cost), rs(x.value),
                     f"{x.abs_return_pct}%" if x.abs_return_pct is not None else "-"])
    el += [Paragraph("Holdings by scheme", ss["Heading3"]),
           _table(rows, [62 * mm, 24 * mm, 18 * mm, 16 * mm, 20 * mm, 20 * mm, 14 * mm]),
           Spacer(1, 4 * mm)]
    el.append(_pies([("Asset allocation", {k: float(v) for k, v in p.allocation.items()}),
                     ("By category", {k: float(v) for k, v in p.by_category.items()})]))

    ter = [["Scheme", "Plan", "TER", "Yearly cost", "Direct TER", "Direct yearly cost"]]
    for x in p.positions:
        ter.append([Paragraph(x.name, small), x.plan, f"{x.ter_pct}%", rs(x.ter_cost_yearly),
                    f"{x.direct_ter_pct}%" if x.direct_ter_pct is not None else "-",
                    rs(x.direct_ter_cost_yearly) if x.direct_ter_cost_yearly is not None else "-"])
    el += [Paragraph("Cost of regular plans (expense ratio)", ss["Heading3"]),
           _table(ter, [70 * mm, 18 * mm, 15 * mm, 25 * mm, 20 * mm, 30 * mm]),
           Paragraph(f"Approximate yearly expense-ratio cost: {rs(p.ter_cost_yearly)} in the "
                     f"regular plans held, versus {rs(p.direct_ter_cost_yearly)} for the same "
                     f"value in direct plans (difference {rs(p.extra_cost_regular_yearly)}). "
                     "Regular plans include distributor commission.", small),
           Spacer(1, 4 * mm),
           Paragraph("Returns are computed from synthetic NAVs. Past performance does not "
                     "indicate future returns. Mutual fund investments are subject to market "
                     "risks; read all scheme-related documents carefully.", small)]
    doc.build(el)
    return buf.getvalue()
