from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from accounts.permissions import applicant_required, recruiter_required  # noqa: F401


def member_required(view):
    """Approved job applicants only (reviewers have approved their application)."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_approved_member:
            messages.info(request, "This opens once your job application is approved.")
            return redirect("dashboard")
        return view(request, *args, **kwargs)

    return login_required(wrapper)


# The hiring pipeline is for recruiters (and superusers).
hiring_required = recruiter_required
