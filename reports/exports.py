"""CSV and PDF downloads. No Django models in here, so it can be tested on its own."""
import csv
import io

from django.http import HttpResponse

FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    """Spreadsheet programs run text that starts with = + - or @ as a formula. Stop that."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(FORMULA_STARTS) else text


def build_csv(header, rows):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    for row in rows:
        writer.writerow([safe_cell(v) for v in row])
    return "﻿" + out.getvalue()  # BOM so Excel reads accents and kina signs correctly


def build_pdf(title, subtitle, header, rows, generated_by=""):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    teal = colors.HexColor("#0b4a50")
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
        title=title, author="Morobe Investment Holdings Limited",
    )
    styles = getSampleStyleSheet()
    cell = ParagraphStyle("cell", parent=styles["BodyText"], fontSize=7.5, leading=9)
    head = ParagraphStyle("head", parent=cell, textColor=colors.white, fontName="Helvetica-Bold")

    def para(value, style=cell):
        text = "" if value is None else str(value)
        return Paragraph(text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), style)

    story = [Paragraph(title, styles["Title"]), Paragraph(subtitle, styles["Normal"]), Spacer(1, 6 * mm)]
    data = [[para(h, head) for h in header]] + [[para(v) for v in row] for row in rows]
    if len(data) == 1:
        story.append(Paragraph("No records match.", styles["Normal"]))
    else:
        width = landscape(A4)[0] - 24 * mm
        table = Table(data, colWidths=[width / len(header)] * len(header), repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), teal),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f6f6")]),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c9d3d3")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(table)
    story += [Spacer(1, 4 * mm), Paragraph(f"{len(rows)} record(s). Confidential. {generated_by}", cell)]

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 8 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def download(fmt, basename, title, subtitle, header, rows, generated_by=""):
    """An HttpResponse with the list as CSV (fmt == "csv") or PDF (anything else)."""
    if fmt == "csv":
        response = HttpResponse(build_csv(header, rows), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{basename}.csv"'
    else:
        response = HttpResponse(build_pdf(title, subtitle, header, rows, generated_by), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{basename}.pdf"'
    response["Cache-Control"] = "no-store"
    return response
