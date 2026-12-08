"""Queries behind the member directory, the recruiter exports and the Board overview."""
from collections import OrderedDict
from decimal import Decimal

from django.db.models import Avg, Count, F

from applications.models import Application, Category
from careers.models import JobApplication, Vacancy
from investors.models import PortfolioSnapshot
from investors.services import bars_from_points
from shares.models import ShareApplication

from .finance import board_finance

ZERO = Decimal("0")

# "review list" = still being looked at; "final list" = approved
REVIEW_STATUSES = ("submitted", "under_review", "info_requested")
FINAL_STATUSES = ("approved",)
LIST_CHOICES = [("final", "Final list (approved)"), ("review", "Review list (waiting for a decision)"), ("all", "Everyone")]
TYPE_CHOICES = [("all", "Investors and job applicants"), ("investor", "Investors only"), ("job", "Job applicants only")]

# Recruiter exports: who is still being considered, and who has an offer or was hired.
STAGE_REVIEW = ("applied", "screening", "interview", "assessment")
STAGE_FINAL = ("offer", "hired")


def parse_directory_filters(params):
    """Reads ?category=a&category=b&type=job&list=final. Unknown values fall back to the default."""
    slugs = [s for s in params.getlist("category") if s]
    kind = params.get("type", "all")
    which = params.get("list", "final")
    return {
        "categories": list(Category.objects.filter(slug__in=slugs).order_by("sort_order")),
        "type": kind if kind in dict(TYPE_CHOICES) else "all",
        "list": which if which in dict(LIST_CHOICES) else "final",
    }


def directory(filters):
    found = Application.objects.select_related("applicant").prefetch_related("categories").order_by("full_name")
    if filters["type"] != "all":
        found = found.filter(application_type=filters["type"])
    if filters["list"] == "final":
        found = found.filter(status__in=FINAL_STATUSES)
    elif filters["list"] == "review":
        found = found.filter(status__in=REVIEW_STATUSES)
    if filters["categories"]:
        found = found.filter(categories__in=filters["categories"]).distinct()
    return found


DIRECTORY_HEADER = ["Name", "Type", "Organisation", "Email", "Phone", "Province", "Categories", "Status", "Applied"]


def directory_row(a):
    return [
        a.full_name, a.get_application_type_display(), a.organisation_name, a.applicant.email, a.phone,
        a.get_province_display(), a.category_names(), a.get_status_display(), a.created_at.strftime("%Y-%m-%d"),
    ]


def category_counts(applications):
    """How many of the listed people are in each category (a person in two categories counts in both)."""
    counts = OrderedDict((c.name, 0) for c in Category.objects.all())
    for a in applications:
        for c in a.categories.all():
            counts[c.name] = counts.get(c.name, 0) + 1
    return [(name, n) for name, n in counts.items()]


def describe_filters(filters):
    cats = ", ".join(c.name for c in filters["categories"]) or "all categories"
    return f"{dict(TYPE_CHOICES)[filters['type']]}. {dict(LIST_CHOICES)[filters['list']]}. Categories: {cats}."


# ---------- recruiter export ----------

def candidates(which, vacancy_id=None):
    found = JobApplication.objects.select_related("vacancy", "member", "member__applicant").prefetch_related(
        "member__categories"
    ).annotate(avg_score=Avg(F("scores__skills") + F("scores__experience") + F("scores__education")))
    if which == "final":
        found = found.filter(stage__in=STAGE_FINAL)
    elif which == "review":
        found = found.filter(stage__in=STAGE_REVIEW)
    if vacancy_id:
        found = found.filter(vacancy_id=vacancy_id)
    return found.order_by("vacancy__title", "member__full_name")


CANDIDATE_HEADER = ["Name", "Applying as", "Email", "Opening", "Stage", "Average score (of 15)", "Categories", "Applied"]


def candidate_row(j):
    m = j.member
    return [
        m.full_name, m.get_application_type_display(), m.applicant.email, j.vacancy.title, j.get_stage_display(),
        "" if j.avg_score is None else f"{j.avg_score:.1f}", m.category_names(), j.created_at.strftime("%Y-%m-%d"),
    ]


# ---------- Board overview ----------

def board_overview():
    """Everything is added up in Python because amounts are encrypted in the database."""
    apps = Application.objects.values("application_type", "status").annotate(n=Count("id"))
    members = {"investor": 0, "job": 0, "approved": 0, "waiting": 0, "not_approved": 0}
    for row in apps:
        members[row["application_type"]] += row["n"]
        if row["status"] == "approved":
            members["approved"] += row["n"]
        elif row["status"] in REVIEW_STATUSES:
            members["waiting"] += row["n"]
        elif row["status"] == "rejected":
            members["not_approved"] += row["n"]
    members["total"] = members["investor"] + members["job"]
    approved_by_type = {
        row["application_type"]: row["n"]
        for row in Application.objects.filter(status="approved").values("application_type").annotate(n=Count("id"))
    }

    per_category = [
        {
            "name": c.name,
            "investors": c.applications.filter(application_type="investor", status="approved").count(),
            "job": c.applications.filter(application_type="job", status="approved").count(),
            "waiting": c.applications.filter(status__in=REVIEW_STATUSES).count(),
        }
        for c in Category.objects.all()
    ]

    stages = {row["stage"]: row["n"] for row in JobApplication.objects.values("stage").annotate(n=Count("id"))}
    funnel = [(label, stages.get(value, 0)) for value, label in JobApplication.Stage.choices]
    openings = {row["status"]: row["n"] for row in Vacancy.objects.values("status").annotate(n=Count("id"))}
    recruitment = {
        "open": Vacancy.open_vacancies().count(), "draft": openings.get("draft", 0), "closed": openings.get("closed", 0),
        "applications": sum(stages.values()), "hired": stages.get("hired", 0), "funnel": funnel,
    }

    finance = board_finance()
    shares = {"waiting": 0, "approved": 0, "not_approved": 0, "paid": 0, "shares_committed": 0, "value_committed": ZERO, "value_paid": ZERO}
    for sa in ShareApplication.objects.all():
        if sa.status == "submitted":
            shares["waiting"] += 1
        elif sa.status == "disapproved":
            shares["not_approved"] += 1
        else:
            shares["approved"] += 1
            shares["shares_committed"] += sa.number_of_shares
            shares["value_committed"] += sa.total_value
            if sa.status == "completed":
                shares["paid"] += 1
                shares["value_paid"] += sa.total_value
    return {
        "shares": shares, "members": members, "approved_by_type": approved_by_type, "per_category": per_category,
        "recruitment": recruitment, "finance": finance,
    }


def monthly_chart(months=18):
    """Total value of all portfolios at each month end. Each investor's latest snapshot counts until a newer one."""
    snaps = list(PortfolioSnapshot.objects.order_by("as_of"))
    if not snaps:
        return None
    latest = OrderedDict()  # (year, month) -> {investor: value}
    seen = {}
    for s in snaps:
        seen[s.investor_id] = s.total_value
        latest[(s.as_of.year, s.as_of.month)] = (s.as_of, dict(seen))
    points = [(as_of, sum(values.values(), ZERO)) for as_of, values in latest.values()][-months:]
    return bars_from_points(points)
