from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from accounts.permissions import staff_role_required
from applications.models import Application
from careers.models import JobApplication, Vacancy
from investors.models import Deposit


@staff_role_required
def control_home(request):
    """A short page of shortcuts for the roles this user holds. The admin site is superuser only."""
    user = request.user
    context = {
        "is_reviewer": user.is_reviewer, "is_recruiter": user.is_recruiter, "is_board": user.is_board,
        "is_superuser": user.is_superuser,
    }
    if user.is_recruiter:
        context["new_applications"] = JobApplication.objects.filter(stage=JobApplication.Stage.APPLIED).count()
        context["open_vacancies"] = Vacancy.open_vacancies().count()
    if user.is_reviewer:
        context["pending_onboarding"] = Application.objects.filter(status__in=Application.REVIEWABLE_STATUSES).count()
    if user.is_superuser:
        context["pending_deposits"] = Deposit.objects.filter(status__in=(Deposit.Status.PENDING, Deposit.Status.SUBMITTED)).count()
    return render(request, "control/home.html", context)
