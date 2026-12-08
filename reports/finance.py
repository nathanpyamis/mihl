"""The Board's finance figures, frozen snapshots and the data behind the Finance page.

Amounts are encrypted in the database, so every total is added up in Python. Only approved
holdings count, and only confirmed deposits count as paid in.
"""
import json
from collections import OrderedDict
from decimal import Decimal

from django.utils import timezone

from investors.models import Commitment, Deposit, Expense, FinanceSnapshot, Holding, PortfolioSnapshot, ReportJob

from .charts import breakdown, cash_bar, delta, flow_chart, line_chart

ZERO = Decimal("0")
MONEY_KEYS = ("invested", "value", "gain", "committed", "confirmed", "pending", "outstanding")


def live_figures():
    """Today's figures, worked out from the books."""
    holdings = list(Holding.objects.filter(approval=Holding.Approval.APPROVED).select_related("investor"))
    invested = sum((h.amount_invested for h in holdings), ZERO)
    value = sum((h.current_value for h in holdings), ZERO)
    gain = value - invested

    labels = dict(Holding.AssetClass.choices)
    by_class = OrderedDict()
    per_investor = {}
    for h in holdings:
        by_class[labels[h.asset_class]] = by_class.get(labels[h.asset_class], ZERO) + h.current_value
        row = per_investor.setdefault(h.investor_id, {"name": h.investor.get_full_name() or h.investor.email, "value": ZERO, "invested": ZERO})
        row["value"] += h.current_value
        row["invested"] += h.amount_invested
    top = sorted(per_investor.values(), key=lambda r: r["value"], reverse=True)[:5]

    committed = sum((c.committed_amount for c in Commitment.objects.all()), ZERO)
    confirmed = pending = ZERO
    for d in Deposit.objects.all():
        if d.status == Deposit.Status.CONFIRMED:
            confirmed += d.amount
        elif d.status in (Deposit.Status.PENDING, Deposit.Status.SUBMITTED):
            pending += d.amount
    return {
        "invested": invested, "value": value, "gain": gain,
        "gain_pct": (gain / invested * 100) if invested else None,
        "committed": committed, "confirmed": confirmed, "pending": pending,
        "outstanding": max(committed - confirmed, ZERO), "investors": len(per_investor), "top": top,
        "by_class": list(by_class.items()), "spend": spend_figures(),
    }


def _month_start(day, back=0):
    """First day of the month `back` months before `day`."""
    index = day.year * 12 + day.month - 1 - back
    return day.replace(year=index // 12, month=index % 12 + 1, day=1)


def spend_figures(today=None):
    """Money going out (approved expenses) and the money-in / money-out picture by month.

    Money in is confirmed deposits. Reversing entries are negative, so they cancel the original.
    """
    today = today or timezone.localdate()
    this_month, last_month, year_start = _month_start(today), _month_start(today, 1), today.replace(month=1, day=1)
    expenses = list(Expense.objects.filter(status=Expense.Status.APPROVED).select_related("category"))
    out_by_month, by_category = {}, {}
    total = month_total = last_total = year_total = ZERO
    for e in expenses:
        total += e.amount
        key = _month_start(e.spent_on)
        out_by_month[key] = out_by_month.get(key, ZERO) + e.amount
        if key == this_month:
            month_total += e.amount
        elif key == last_month:
            last_total += e.amount
        if e.spent_on >= year_start:
            year_total += e.amount
            by_category[e.category.name] = by_category.get(e.category.name, ZERO) + e.amount
    in_by_month, in_total = {}, ZERO
    for d in Deposit.objects.filter(status=Deposit.Status.CONFIRMED):
        in_total += d.amount
        when = (d.confirmed_at or d.created_at).date()
        key = _month_start(when)
        in_by_month[key] = in_by_month.get(key, ZERO) + d.amount
    months = [_month_start(today, back) for back in range(11, -1, -1)]
    flow = [(m, in_by_month.get(m, ZERO), out_by_month.get(m, ZERO)) for m in months]
    return {
        "month": month_total, "last_month": last_total, "year": year_total, "all": total,
        "money_in": in_total, "net": in_total - total,
        "by_category": sorted(by_category.items(), key=lambda r: r[1], reverse=True), "flow": flow,
        "count": len(expenses),
    }


def _spend_delta(current, previous):
    """Spending going up is bad: the arrow still points up, but the colour is the warning colour."""
    change = delta(current, previous)
    if change and change["dir"] == "up":
        change["tone"] = "down"
    elif change and change["dir"] == "down":
        change["tone"] = "up"
    return change


# ---------- frozen snapshots ----------

def snapshot_payload(figures):
    """The numbers worth keeping, as JSON-safe text. Decimals are stored as strings so no precision is lost."""
    data = {key: str(figures[key]) for key in MONEY_KEYS}
    data["investors"] = figures["investors"]
    data["expenses_total"] = str(figures["spend"]["all"])
    data["expenses_by_category"] = [{"label": label, "value": str(amount)} for label, amount in figures["spend"]["by_category"]]
    data["by_class"] = [{"label": label, "value": str(amount)} for label, amount in figures["by_class"]]
    return json.dumps(data)


def snapshot_figures(snapshot):
    """Frozen figures with the amounts turned back into Decimal."""
    data = snapshot.figures
    out = {key: Decimal(data[key]) for key in MONEY_KEYS if key in data}
    out["investors"] = data.get("investors", 0)
    if "expenses_total" in data:
        out["expenses_total"] = Decimal(data["expenses_total"])
    out["by_class"] = [(row["label"], Decimal(row["value"])) for row in data.get("by_class", [])]
    out["period_end"] = snapshot.period_end
    return out


def freeze_snapshot(period_end=None, user=None, source=FinanceSnapshot.Source.AUTO):
    """Freeze today's figures. If the date already has a snapshot it is returned unchanged: frozen means frozen."""
    period_end = period_end or timezone.localdate()
    existing = FinanceSnapshot.objects.filter(period_end=period_end).first()
    if existing:
        return existing, False
    snap = FinanceSnapshot.objects.create(
        period_end=period_end, data=snapshot_payload(live_figures()), source=source, created_by=user
    )
    return snap, True


# ---------- the Finance page ----------

def _legacy_points():
    """Before any snapshot is frozen, draw the trend from the investors' own portfolio snapshots."""
    snaps = list(PortfolioSnapshot.objects.order_by("as_of"))
    latest, seen = OrderedDict(), {}
    for s in snaps:
        seen[s.investor_id] = s.total_value
        latest[(s.as_of.year, s.as_of.month)] = (s.as_of, dict(seen))
    return [(as_of, sum(values.values(), ZERO)) for as_of, values in latest.values()]


def approvals_waiting():
    submitted = Deposit.objects.filter(status=Deposit.Status.SUBMITTED).count()
    unchecked = Deposit.objects.filter(status=Deposit.Status.PENDING).count()
    new_holdings = Holding.objects.filter(approval=Holding.Approval.PENDING).count()
    valuations = Holding.objects.filter(approval=Holding.Approval.APPROVED, proposed_by__isnull=False).count()
    expenses = Expense.objects.filter(status=Expense.Status.PENDING).count()
    return {
        "deposits_to_approve": submitted, "deposits_to_check": unchecked,
        "holdings_to_approve": new_holdings, "valuations_to_approve": valuations, "expenses_to_approve": expenses,
        "total": submitted + new_holdings + valuations + expenses,
    }


def board_finance(months=18):
    fig = live_figures()
    today = timezone.localdate()
    snaps = list(FinanceSnapshot.objects.order_by("period_end"))
    earlier = [s for s in snaps if s.period_end < today]
    base = snapshot_figures(earlier[-1]) if earlier else None

    if snaps:
        points = [(s.period_end, snapshot_figures(s)["value"]) for s in snaps]
        if points[-1][0] < today:
            points.append((today, fig["value"]))  # today's live value closes the line
        source = "frozen"
    else:
        points, source = _legacy_points(), "legacy"
    points = points[-months:]

    def change(key):
        return delta(fig[key], base[key]) if base else None

    fig.update({
        "compare_date": base["period_end"] if base else None,
        "d_value": change("value"), "d_invested": change("invested"), "d_gain": change("gain"),
        "d_committed": change("committed"), "d_confirmed": change("confirmed"),
        "trend": line_chart(points), "trend_source": source, "trend_count": len(points),
        "trend_change": delta(points[-1][1], points[0][1]) if len(points) > 1 else None,
        "allocation": breakdown(fig["by_class"]),
        "d_spend": _spend_delta(fig["spend"]["month"], fig["spend"]["last_month"]),
        "spend_breakdown": breakdown(fig["spend"]["by_category"]), "flow": flow_chart(fig["spend"]["flow"]),
        "cash": cash_bar(fig["committed"], fig["confirmed"], fig["pending"]),
        "approvals": approvals_waiting(),
        "latest_snapshot": snaps[-1] if snaps else None,
        "jobs": list(ReportJob.objects.select_related("requested_by")[:5]),
    })
    return fig
