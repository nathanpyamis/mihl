"""Access rules shared by every app. Roles come from group membership (see accounts.models)."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def _role_required(test):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not test(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return login_required(wrapper)

    return decorator


reviewer_required = _role_required(lambda u: u.is_reviewer)
recruiter_required = _role_required(lambda u: u.is_recruiter)
board_required = _role_required(lambda u: u.is_board)
directory_required = _role_required(lambda u: u.is_reviewer or u.is_board)  # member directory and its downloads
news_poster_required = _role_required(lambda u: u.can_post_news)
staff_role_required = _role_required(lambda u: u.has_staff_role)


def feed_required(view):
    """Approved investors and job applicants, plus reviewers, recruiters and the board."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.can_use_feed:
            messages.info(request, "The feed opens once your application is approved.")
            return redirect("dashboard")
        return view(request, *args, **kwargs)

    return login_required(wrapper)


def applicant_required(view):
    """Approved investors or approved job applicants."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_approved_applicant:
            messages.info(request, "This opens once your application is approved.")
            return redirect("dashboard")
        return view(request, *args, **kwargs)

    return login_required(wrapper)
