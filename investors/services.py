from collections import OrderedDict
from decimal import Decimal

from .models import CapitalCall, Commitment, Deposit, Holding, PortfolioSnapshot

ZERO = Decimal("0")
PALETTE = ["#0b4a50", "#e3a72f", "#2a8d93", "#b3611f", "#6b8e23", "#7a4e9c", "#4f6d7a", "#a33b3b"]


def portfolio_summary(user):
    """Totals, allocation and chart data. Amounts are encrypted, so everything is added up in Python."""
    holdings = list(Holding.objects.filter(investor=user, approval=Holding.Approval.APPROVED))
    invested = sum((h.amount_invested for h in holdings), ZERO)
    value = sum((h.current_value for h in holdings), ZERO)
    gain = value - invested
    gain_pct = (gain / invested * 100) if invested else None

    by_class = OrderedDict()
    labels = dict(Holding.AssetClass.choices)
    for h in sorted(holdings, key=lambda h: h.current_value, reverse=True):
        by_class[h.asset_class] = by_class.get(h.asset_class, ZERO) + h.current_value
    allocation, start = [], Decimal("0")
    for i, (key, amount) in enumerate(by_class.items()):
        pct = (amount / value * 100) if value else ZERO
        allocation.append({"label": labels[key], "value": amount, "pct": round(pct, 1), "color": PALETTE[i % len(PALETTE)]})
    stops, running = [], 0.0
    for item in allocation:
        end = running + float(item["pct"])
        stops.append(f'{item["color"]} {running:.2f}% {end:.2f}%')
        running = end
    donut = "conic-gradient(" + ", ".join(stops) + ")" if stops else "none"

    return {
        "holdings": holdings, "invested": invested, "value": value, "gain": gain, "gain_pct": gain_pct,
        "allocation": allocation, "donut": donut, "chart": performance_chart(user),
    }


def performance_chart(user, width=600, height=180, pad=14):
    snaps = list(PortfolioSnapshot.objects.filter(investor=user))
    if len(snaps) < 2:
        return None
    values = [s.total_value for s in snaps]
    low, high = min(values), max(values)
    span = (high - low) or Decimal("1")
    points = []
    for i, s in enumerate(snaps):
        x = pad + (width - 2 * pad) * i / (len(snaps) - 1)
        y = height - pad - (height - 2 * pad) * float((s.total_value - low) / span)
        points.append(f"{x:.1f},{y:.1f}")
    return {
        "width": width, "height": height, "points": " ".join(points),
        "first": snaps[0], "last": snaps[-1], "low": low, "high": high,
    }


def commitment_summary(user):
    """Per commitment: committed, paid (confirmed deposits), outstanding, and each call's status."""
    from django.utils import timezone

    today = timezone.localdate()
    commitments = list(Commitment.objects.filter(investor=user).prefetch_related("calls", "deposits"))
    rows, total_outstanding = [], ZERO
    for c in commitments:
        confirmed = [d for d in c.deposits.all() if d.status == Deposit.Status.CONFIRMED]
        paid = sum((d.amount for d in confirmed), ZERO)
        outstanding = max(c.committed_amount - paid, ZERO)
        total_outstanding += outstanding
        calls = []
        for call in c.calls.all():
            call_paid = sum((d.amount for d in confirmed if d.call_id == call.pk), ZERO)
            remaining = max(call.amount - call_paid, ZERO)
            if remaining == 0:
                state = "Paid"
            elif call.due_date < today:
                state = "Overdue"
            else:
                state = "Outstanding"
            calls.append({"call": call, "paid": call_paid, "remaining": remaining, "state": state})
        rows.append({"commitment": c, "paid": paid, "outstanding": outstanding, "calls": calls})
    return {"rows": rows, "total_outstanding": total_outstanding}


def bar_chart(user, range_key="all", width=960, height=300):
    """Bars of total portfolio value per valuation date, drawn as SVG by the template.

    Dates are not encrypted, so the range is filtered in SQL. Values are encrypted, so scaling is done here.
    """
    from datetime import timedelta

    from django.utils import timezone

    queryset = PortfolioSnapshot.objects.filter(investor=user)
    months = {"6m": 6, "12m": 12}.get(range_key)
    if months:
        queryset = queryset.filter(as_of__gte=timezone.localdate() - timedelta(days=30 * months))
    snaps = list(queryset)[-24:]
    return bars_from_points([(s.as_of, s.total_value) for s in snaps], width, height)


def bars_from_points(points, width=960, height=300):
    """Bar chart geometry for a list of (date, value) pairs. Shared by the investor and board charts."""
    if not points:
        return None

    left, right, top, bottom = 64, 12, 14, 34
    plot_w, plot_h = width - left - right, height - top - bottom
    peak = max(value for _, value in points) or Decimal("1")
    slot = plot_w / len(points)
    bar_w = min(36.0, slot * 0.6)
    step = 1 if len(points) <= 12 else 2
    bars = []
    for i, (as_of, value) in enumerate(points):
        h = float(value / peak) * plot_h
        x = left + slot * i + (slot - bar_w) / 2
        bars.append({
            "x": round(x, 1), "y": round(top + plot_h - h, 1), "w": round(bar_w, 1), "h": round(max(h, 1.0), 1),
            "lx": round(x + bar_w / 2, 1), "label": as_of.strftime("%b %y"), "show": i % step == 0,
            "value": value,
        })
    ticks = [
        {"y": round(top + plot_h - plot_h * k / 4, 1), "label": f"{float(peak) * k / 4:,.0f}"} for k in range(5)
    ]
    return {
        "width": width, "height": height, "left": left, "right": width - right, "tick_x": left - 8,
        "label_y": height - 12, "bars": bars, "ticks": ticks,
    }
