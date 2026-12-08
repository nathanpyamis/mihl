from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from .models import Application, Review


def record_review(application, reviewer, decision, comment="", message_to_applicant=""):
    """Save a committee member's vote and move the application to its new status.

    - A request for information stops the review immediately and returns the application to the applicant.
    - Otherwise the application is decided once REVIEW_APPROVALS_REQUIRED members approve (or reject).
    """
    with transaction.atomic():
        app = Application.objects.select_for_update().get(pk=application.pk)
        if app.applicant_id == reviewer.pk:
            raise PermissionDenied("You cannot review your own application.")
        if not app.is_reviewable:
            raise ValidationError("This application is no longer open for review.")

        Review.objects.update_or_create(
            application=app,
            reviewer=reviewer,
            round=app.round,
            defaults={
                "decision": decision,
                "comment": comment,
                "message_to_applicant": message_to_applicant,
            },
        )

        votes = Review.objects.filter(application=app, round=app.round)
        approvals = votes.filter(decision=Review.Decision.APPROVE).count()
        rejections = votes.filter(decision=Review.Decision.REJECT).count()
        needed = settings.REVIEW_APPROVALS_REQUIRED

        if decision == Review.Decision.REQUEST_INFO:
            app.status = Application.Status.INFO_REQUESTED
        elif approvals >= needed:
            app.status = Application.Status.APPROVED
        elif rejections >= needed:
            app.status = Application.Status.REJECTED
        else:
            app.status = Application.Status.UNDER_REVIEW
        app.save(update_fields=["status", "updated_at"])
        return app
