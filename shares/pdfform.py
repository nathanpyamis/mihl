"""The printable share purchase application form. Plain Python so it can be tested without Django."""
import io


def build_form_pdf(reference, heading, rows, official_rows, contact_lines, year, footnote, logo_path=None):
    """`rows` and `official_rows` are lists of (label, value). Returns PDF bytes."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ink = colors.HexColor("#1b1b1b")
    teal = colors.HexColor("#0b4a50")
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=12 * mm, bottomMargin=14 * mm,
        title=f"Share purchase application {reference}", author="Morobe Investment Holdings Limited",
    )
    base = getSampleStyleSheet()["BodyText"]
    small = ParagraphStyle("small", parent=base, fontSize=8.5, leading=11, textColor=ink)
    label = ParagraphStyle("label", parent=base, fontSize=9.5, leading=12, alignment=2, fontName="Helvetica-Bold", textColor=ink)
    value = ParagraphStyle("value", parent=base, fontSize=10, leading=13, textColor=ink)
    centre = ParagraphStyle("centre", parent=label, alignment=1)
    title = ParagraphStyle("title", parent=base, fontSize=15, leading=19, alignment=1, fontName="Helvetica-Bold", textColor=teal)
    sub = ParagraphStyle("sub", parent=base, fontSize=10.5, leading=14, fontName="Helvetica-Bold", textColor=ink)

    def esc(text):
        return str(text if text not in (None, "") else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")

    story = []
    left = Image(logo_path, width=30 * mm, height=26.6 * mm) if logo_path else Paragraph("MIHL", title)
    right = [Paragraph(esc(line), small) for line in contact_lines]
    head = Table([[left, right]], colWidths=[40 * mm, 138 * mm])
    head.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, ink), ("LINEAFTER", (0, 0), (0, 0), 0.8, ink),
                              ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (0, 0), (0, 0), "CENTER"),
                              ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story += [head, Spacer(1, 4 * mm), Paragraph(f"SHARE PURCHASE APPLICATION FORM-{year}", title),
              Paragraph(f"Reference: {esc(reference)}", ParagraphStyle("ref", parent=small, alignment=1)), Spacer(1, 3 * mm),
              Paragraph(esc(heading), sub), Spacer(1, 1 * mm)]

    def grid(data, band=None):
        table = Table([[Paragraph(esc(k), label), Paragraph(esc(v), value)] for k, v in data], colWidths=[66 * mm, 112 * mm])
        style = [("GRID", (0, 0), (-1, -1), 0.7, ink), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
        table.setStyle(TableStyle(style))
        return table

    story.append(grid(rows))
    official = Table([[Paragraph("OFFICIAL USE ONLY", centre)]], colWidths=[178 * mm])
    official.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.7, ink), ("TOPPADDING", (0, 0), (-1, -1), 4),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eef3f3"))]))
    story += [official, grid(official_rows), Spacer(1, 6 * mm), Paragraph(f"<i>{esc(footnote)}</i>", small)]

    doc.build(story)
    return buffer.getvalue()
