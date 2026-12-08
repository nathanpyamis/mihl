"""Chart geometry and change figures for the Board finance page. Plain Python, no Django, so it can be tested alone."""
from decimal import Decimal

PALETTE = ["#0b4a50", "#e3a72f", "#2a8d93", "#b3611f", "#6b8e23", "#7a4e9c", "#4f6d7a", "#a33b3b"]


def delta(current, previous):
    """How much an amount moved since the last frozen snapshot.

    Returns None when there is nothing to compare with. `dir` is "up", "down" or "flat".
    """
    if current is None or previous is None:
        return None
    change = Decimal(current) - Decimal(previous)
    pct = (change / abs(Decimal(previous)) * 100) if previous else None
    return {"amount": change, "pct": pct, "dir": "up" if change > 0 else "down" if change < 0 else "flat"}


def nice_ceiling(value):
    """The next round number at or above `value` (1, 2, 2.5, 5 times a power of ten)."""
    value = float(value)
    if value <= 0:
        return 1.0
    magnitude = 10 ** (len(str(int(value))) - 1) if value >= 1 else 1
    for step in (1, 2, 2.5, 5, 10):
        if value <= step * magnitude:
            return float(step * magnitude)
    return float(10 * magnitude)


def compact(value):
    """250000 -> 250k, 1500000 -> 1.5M."""
    value = float(value)
    if abs(value) >= 1_000_000:
        text = f"{value / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return text + "M"
    if abs(value) >= 1_000:
        text = f"{value / 1_000:.1f}".rstrip("0").rstrip(".")
        return text + "k"
    return f"{value:.0f}"


def line_chart(points, width=720, height=280):
    """Area-and-line geometry for [(date, Decimal)] points, oldest first. The axis starts at zero."""
    if not points:
        return None
    left, right, top, bottom = 56, 18, 16, 34
    plot_w, plot_h = width - left - right, height - top - bottom
    ceiling = nice_ceiling(max(float(v) for _, v in points))
    base = top + plot_h
    n = len(points)
    step_label = 1 if n <= 8 else 2 if n <= 16 else 3
    dots, xs = [], []
    for i, (when, value) in enumerate(points):
        x = left + (plot_w * i / (n - 1) if n > 1 else plot_w / 2)
        y = base - plot_h * float(value) / ceiling
        xs.append((x, y))
        dots.append({
            "x": round(x, 1), "y": round(y, 1), "label": when.strftime("%b %y") if hasattr(when, "strftime") else str(when),
            "value": value, "show": i % step_label == 0 or i == n - 1,
        })
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in xs)
    area = f"M{xs[0][0]:.1f},{base:.1f} " + " ".join(f"L{x:.1f},{y:.1f}" for x, y in xs) + f" L{xs[-1][0]:.1f},{base:.1f} Z"
    ticks = [{"y": round(base - plot_h * k / 4, 1), "label": compact(ceiling * k / 4)} for k in range(5)]
    return {
        "width": width, "height": height, "left": left, "right": width - right, "tick_x": left - 8, "label_y": height - 10,
        "line": line, "area": area, "dots": dots, "ticks": ticks, "single": n == 1,
    }


def breakdown(items):
    """[(label, amount)] -> rows with a share of the total and a colour, largest first. Shares add up to 100."""
    rows = sorted(((label, Decimal(amount)) for label, amount in items if Decimal(amount) > 0), key=lambda r: r[1], reverse=True)
    total = sum((a for _, a in rows), Decimal("0"))
    if not total:
        return []
    out, used = [], Decimal("0")
    for i, (label, amount) in enumerate(rows):
        pct = (amount / total * 100).quantize(Decimal("0.1"))
        if i == len(rows) - 1:
            pct = max(Decimal("100") - used, Decimal("0"))
        used += pct
        out.append({"label": label, "value": amount, "pct": pct, "width": float(pct), "color": PALETTE[i % len(PALETTE)]})
    return out


def cash_bar(committed, confirmed, waiting):
    """How a commitment total splits into paid in, waiting to be confirmed and not yet paid. Percentages add up to 100."""
    committed, confirmed, waiting = Decimal(committed), max(Decimal(confirmed), Decimal("0")), max(Decimal(waiting), Decimal("0"))
    if committed <= 0:
        return None
    paid = min(confirmed, committed)
    wait = min(waiting, committed - paid)
    open_ = committed - paid - wait
    paid_pct = (paid / committed * 100).quantize(Decimal("0.1"))
    wait_pct = (wait / committed * 100).quantize(Decimal("0.1"))
    return {
        "paid": paid, "waiting": wait, "unpaid": open_,
        "paid_pct": paid_pct, "waiting_pct": wait_pct, "unpaid_pct": max(Decimal("100") - paid_pct - wait_pct, Decimal("0")),
        "over": confirmed > committed,
    }


def flow_chart(points, width=720, height=280):
    """Grouped bars, money in against money out, for [(date, in_amount, out_amount)] oldest first."""
    if not points:
        return None
    left, right, top, bottom = 56, 18, 16, 34
    plot_w, plot_h = width - left - right, height - top - bottom
    ceiling = nice_ceiling(max(max(float(a), float(b)) for _, a, b in points) or 1)
    base = top + plot_h
    slot = plot_w / len(points)
    bar_w = min(26.0, slot * 0.34)
    bars, labels = [], []
    for i, (when, money_in, money_out) in enumerate(points):
        centre = left + slot * i + slot / 2
        for kind, value, dx in (("in", money_in, -bar_w - 1), ("out", money_out, 1)):
            h = max(plot_h * max(float(value), 0.0) / ceiling, 1.0 if value else 0.0)
            bars.append({"kind": kind, "x": round(centre + dx, 1), "y": round(base - h, 1), "w": round(bar_w, 1), "h": round(h, 1),
                         "label": when.strftime("%b %y"), "value": value})
        labels.append({"x": round(centre, 1), "label": when.strftime("%b %y"), "show": len(points) <= 8 or i % 2 == 0 or i == len(points) - 1})
    ticks = [{"y": round(base - plot_h * k / 4, 1), "label": compact(ceiling * k / 4)} for k in range(5)]
    return {"width": width, "height": height, "left": left, "right": width - right, "tick_x": left - 8, "label_y": height - 10,
            "bars": bars, "labels": labels, "ticks": ticks}
