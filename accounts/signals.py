from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver

from .models import AuditLog


@receiver(user_logged_in)
def log_login(sender, request, user, **kwargs):
    AuditLog.objects.create(user=user, action="login", ip_address=(request.META.get("REMOTE_ADDR") if request else None) or None)


@receiver(user_login_failed)
def log_failed_login(sender, credentials, request=None, **kwargs):
    AuditLog.objects.create(
        action="login_failed",
        target=str(credentials.get("username", ""))[:200],
        ip_address=(request.META.get("REMOTE_ADDR") if request else None) or None,
    )
