"""The Board finance report as a PDF. Takes plain data, no Django, so it can be tested alone."""
import io
from decimal import Decimal


def kina(value, places=0):
    amount = Decimal(str(value))
    sign = "-" if amount < 0 else ""
    return f"{sign}K{abs(amount):,.{places}f}"


def signed(value):
    amount = Decimal(str(value))
    return ("+" if amount > 0 else "") + kina(amount)


def build_board_pdf(figures, history, as_at, label, generated_by=""):
    """figures: dict of Decimals (invested, value, gain, gain_pct, committed, confirmed, pending, outstanding, by_class).
    history: [(date, value)] oldest first. as_at: date. label: e.g. "Frozen snapshot" or "Live figures"."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    teal, amber = colors.HexColor("#0b4a50"), colors.HexColor("#e3a72f")
    ok, bad, ink, mute = colors.HexColor("#177a45"), colors.HexColor("#c0392b"), colors.HexColor("#14292c"), colors.HexColor("#5c7174")
    styles = getSampleStyleSheet()
    base = ParagraphStyle("b", parent=styles["BodyText"], fontSize=9.5, leading=13, textColor=ink)
    small = ParagraphStyle("s", parent=base, fontSize=8, leading=10, textColor=mute)
    h2 = ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=12, spaceBefore=10, spaceAfter=5, textColor=teal)
    title = ParagraphStyle("t", parent=base, fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=teal)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title="MIHL finance report", author="Morobe Investment Holdings Limited")
    width = A4[0] - 32 * mm
    gain = Decimal(str(figures["gain"]))
    gain_color = ok if gain > 0 else bad if gain < 0 else mute
    pct = figures.get("gain_pct")
    gain_text = signed(gain) + (f" ({Decimal(str(pct)):+.1f}%)" if pct is not None else "")

    story = [
        Paragraph("Morobe Investment Holdings Limited", small),
        Paragraph("Finance report", title),
        Paragraph(f"{label}. As at {as_at.strftime('%d %B %Y')}.", base),
        Spacer(1, 6 * mm),
    ]

    hero = Table(
        [[Paragraph("PORTFOLIO VALUE", small), Paragraph("GAIN OVER CAPITAL INVESTED", small)],
         [Paragraph(f'<font size="22"><b>{kina(figures["value"])}</b></font>', base),
          Paragraph(f'<font size="22" color="{gain_color.hexval().replace("0x", "#")}"><b>{gain_text}</b></font>', base)],
         [Paragraph(f"Capital invested {kina(figures['invested'])}", small), Paragraph("Green is a gain, red is a loss", small)]],
        colWidths=[width * 0.5, width * 0.5],
    )
    hero.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#c9d3d3")), ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f2f6f6")),
        ("LINEBEFORE", (1, 0), (1, -1), 0.4, colors.HexColor("#c9d3d3")),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story += [hero, Paragraph("Money in", h2)]

    committed = Decimal(str(figures["committed"]))
    rows = [["Committed by investors", kina(committed)],
            ["Deposits confirmed (paid in)", kina(figures["confirmed"])],
            ["Deposits waiting for confirmation", kina(figures["pending"])],
            ["Still to be paid in", kina(figures["outstanding"])]]
    story.append(_table(rows, width, colors, TableStyle, Table, base, [0.7, 0.3]))

    spend = figures.get("spend")
    if spend:
        story.append(Paragraph("Money out", h2))
        net = Decimal(str(spend["net"]))
        rows = [["Spent this month", kina(spend["month"])], ["Spent last month", kina(spend["last_month"])],
                ["Spent this year", kina(spend["year"])], ["Spent, all time", kina(spend["all"])],
                ["Money in (confirmed deposits), all time", kina(spend["money_in"])],
                ["Net cash (money in less money out)", kina(net)]]
        story.append(_table(rows, width, colors, TableStyle, Table, base, [0.7, 0.3]))
        cats = [[label, kina(v)] for label, v in spend["by_category"]]
        if cats:
            story.append(Paragraph("Spending by category this year", h2))
            story.append(_table(cats, width, colors, TableStyle, Table, base, [0.7, 0.3]))

    story.append(Paragraph("Value by asset class", h2))
    total = sum((Decimal(str(v)) for _, v in figures["by_class"]), Decimal("0"))
    alloc = [[label, kina(v), f"{(Decimal(str(v)) / total * 100):.1f}%" if total else ""] for label, v in
             sorted(figures["by_class"], key=lambda r: -Decimal(str(r[1])))]
    story.append(_table(alloc or [["No holdings recorded", "", ""]], width, colors, TableStyle, Table, base, [0.5, 0.3, 0.2]))

    story.append(Paragraph("Portfolio value over time", h2))
    hist, prev = [], None
    for when, value in history:
        value = Decimal(str(value))
        move = "" if prev is None else signed(value - prev)
        hist.append([when.strftime("%d %b %Y"), kina(value), move])
        prev = value
    story.append(_table(hist or [["No history yet", "", ""]], width, colors, TableStyle, Table, base, [0.4, 0.35, 0.25]))
    story += [Spacer(1, 6 * mm),
              Paragraph(f"Confidential. Figures use approved holdings and confirmed deposits only. {generated_by}", small)]

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFillColor(amber)
        canvas.rect(0, A4[1] - 5 * mm, A4[0], 5 * mm, stroke=0, fill=1)
        canvas.setFillColor(mute)
        canvas.setFont("Helvetica", 7.5)
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def _table(rows, width, colors, TableStyle, Table, base, shares):
    from reportlab.platypus import Paragraph
    data = [[Paragraph(str(c), base) for c in row] for row in rows]
    table = Table(data, colWidths=[width * s for s in shares])
    table.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor("#f2f6f6")]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#d9e2e2")),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return table
