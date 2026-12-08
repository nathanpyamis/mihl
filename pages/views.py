from django.shortcuts import render

from applications.models import Application

from . import content


def _membership_state(user):
    """What the Investment page should offer this visitor."""
    state = {"signed_in": user.is_authenticated, "application": None}
    if user.is_authenticated:
        state["application"] = Application.objects.filter(applicant=user).first()
    return state


def home(request):
    return render(request, "pages/home.html", {
        "activities": content.ACTIVITIES, "services": content.SERVICES, "steps": content.HOW_IT_WORKS,
        "faq": content.FAQ, "mission": content.MISSION,
    })


def about(request):
    return render(request, "pages/about.html", {
        "mission": content.MISSION, "vision": content.VISION, "values": content.VALUES,
        "faith": content.FAITH, "activities": content.ACTIVITIES,
    })


def services(request):
    return render(request, "pages/services.html", {"intro": content.SERVICES_INTRO, "services": content.SERVICES})


def investment(request):
    return render(request, "pages/investment.html", {
        "intro": content.INVESTMENT_INTRO, "investment_text": content.INVESTMENT_CARD, "job_text": content.JOB_CARD,
        "required_text": content.MEMBERSHIP_REQUIRED, "steps": content.HOW_IT_WORKS, **_membership_state(request.user),
    })
