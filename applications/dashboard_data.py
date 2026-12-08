"""Builds the numbers and lists shown on the dashboard, depending on what the signed-in user is."""
from decimal import Decimal

from django.db.models import Count

from careers.models import JobApplication, Vacancy
from investors.models import NewsPost
from investors.services import bar_chart, commitment_summary, portfolio_summary

from .models import Application

ZERO = Decimal("0")
RANGES = [("all", "All"), ("12m", "12 months"), ("6m", "6 months")]


def _investor_block(user, range_key):
    summary = portfolio_summary(user)
    funding = commitment_summary(user)
    committed = sum((r["commitment"].committed_amount for r in funding["rows"]), ZERO)
    paid = sum((r["paid"] for r in funding["rows"]), ZERO)
    return {
        "s": summary,
        "holding_rows": [{"h": h, "gain": h.current_value - h.amount_invested} for h in summary["holdings"][:8]],
        "holding_count": len(summary["holdings"]),
        "outstanding": funding["total_outstanding"],
        "committed": committed,
        "paid": paid,
        "paid_pct": int(paid / committed * 100) if committed else 0,
        "has_commitments": bool(funding["rows"]),
        "chart": bar_chart(user, range_key),
        "range_key": range_key,
        "ranges": RANGES,
        "news": NewsPost.objects.filter(is_published=True).order_by("-published_at")[:5],
    }


def _member_block(application):
    job_apps = list(application.job_applications.select_related("vacancy", "vacancy__department")[:8])
    return {
        "applications": job_apps,
        "application_count": application.job_applications.count(),
        "open_count": Vacancy.open_vacancies("job").count(),
        "document_count": application.documents.count(),
        "link_count": application.links.count(),
        "latest_vacancies": Vacancy.open_vacancies("job").select_related("department")[:5],
    }


def _reviewer_block():
    counts = {row["status"]: row["n"] for row in Application.objects.values("status").annotate(n=Count("id"))}
    waiting = counts.get("submitted", 0) + counts.get("under_review", 0)
    queue = Application.objects.filter(status__in=Application.REVIEWABLE_STATUSES).select_related("applicant").order_by("created_at")[:8]
    return {
        "waiting": waiting,
        "info_requested": counts.get("info_requested", 0),
        "approved": counts.get("approved", 0),
        "rejected": counts.get("rejected", 0),
        "queue": queue,
    }


def _onboarding_steps(application):
    if application is None:
        return [
            {"n": 1, "title": "Account created", "note": "You are signed in.", "state": "done"},
            {"n": 2, "title": "Submit your application", "note": "Choose investor or job applicant.", "state": "now"},
            {"n": 3, "title": "Committee review", "note": "We review your documents.", "state": ""},
            {"n": 4, "title": "Decision", "note": "You get access to your portal.", "state": ""},
        ]
    status = application.status
    review_state = "now" if status in ("submitted", "under_review", "info_requested") else "done"
    review_note = {
        "submitted": "Waiting for the committee.",
        "under_review": "The committee is reviewing.",
        "info_requested": "More information requested. Update your application.",
    }.get(status, "Review complete.")
    decision = {"approved": ("Approved", "done"), "rejected": ("Not approved", "now")}.get(status, ("Decision", ""))
    return [
        {"n": 1, "title": "Account created", "note": "You are signed in.", "state": "done"},
        {"n": 2, "title": "Application submitted", "note": application.get_application_type_display(), "state": "done"},
        {"n": 3, "title": "Committee review", "note": review_note, "state": review_state},
        {"n": 4, "title": decision[0], "note": "You get access to your portal." if status != "rejected" else "See the committee’s message.", "state": decision[1]},
    ]


def build(user, range_key="all"):
    if range_key not in dict(RANGES):
        range_key = "all"
    application = Application.objects.filter(applicant=user).first()
    approved = application is not None and application.status == Application.Status.APPROVED
    is_investor = approved and application.application_type == Application.Type.INVESTOR
    is_member = approved and application.application_type == Application.Type.JOB
    is_reviewer = user.is_reviewer

    context = {"application": application, "investor": None, "member": None, "reviewer": None, "onboarding": None, "recruiter": None}
    context["is_board"] = user.is_board
    figs, subtitle = [], ""

    if is_investor:
        context["investor"] = block = _investor_block(user, range_key)
        s = block["s"]
        figs = [
            {"label": "Current value", "value": s["value"], "money": True},
            {"label": "Outstanding commitments", "value": block["outstanding"], "money": True},
        ]
        if s["gain_pct"] is not None:
            direction = "up" if s["gain"] >= 0 else "down"
            subtitle = f"Your portfolio is {direction} {abs(s['gain_pct']):.1f}% on the capital you have invested."
        else:
            subtitle = "Here is your portfolio at a glance."
    elif is_member:
        context["member"] = block = _member_block(application)
        figs = [
            {"label": "Open vacancies", "value": block["open_count"]},
            {"label": "My applications", "value": block["application_count"]},
        ]
        subtitle = "Browse open vacancies and follow your applications."
    elif application is not None or not user.has_staff_role:
        context["onboarding"] = _onboarding_steps(application)
        figs = [{"label": "Application", "value": application.get_status_display() if application else "Not started"}]
        subtitle = "Follow your application here." if application else "Choose how you want to apply."

    if is_reviewer:
        context["reviewer"] = block = _reviewer_block()
        if not (is_investor or is_member):
            figs = [{"label": "Awaiting review", "value": block["waiting"]}, {"label": "More info requested", "value": block["info_requested"]}]
            subtitle = "Applications are waiting for the review committee."

    if user.is_recruiter:
        context["recruiter"] = {
            "open": Vacancy.open_vacancies().count(),
            "new": JobApplication.objects.filter(stage="applied").count(),
            "total": JobApplication.objects.count(),
        }
        if not (is_investor or is_member or is_reviewer):
            figs = [{"label": "Open openings", "value": context["recruiter"]["open"]}, {"label": "New applicants", "value": context["recruiter"]["new"]}]
            subtitle = "Post openings and follow the people applying."
    if user.is_board:
        if not (is_investor or is_member or is_reviewer or user.is_recruiter):
            subtitle = "Open the Board overview for performance, finance and members."
            figs = [{"label": "Members and applicants", "value": Application.objects.count()}]

    context["share_apps"] = list(user.share_applications.all()[:3])

    context["welcome"] = {"subtitle": subtitle, "figs": figs}
    return context
