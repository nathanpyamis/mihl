from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


def investor_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_approved_investor:
            messages.info(request, "The investor portal opens once your investor application is approved.")
            return redirect("dashboard")
        return view(request, *args, **kwargs)

    return login_required(wrapper)
