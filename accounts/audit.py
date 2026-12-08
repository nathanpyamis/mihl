from .models import AuditLog


def audit(request, action, target=""):
    """Record who did what. Call it when sensitive data is opened or changed."""
    user = getattr(request, "user", None)
    AuditLog.objects.create(
        user=user if user is not None and user.is_authenticated else None,
        action=action[:60],
        target=str(target)[:200],
        ip_address=request.META.get("REMOTE_ADDR") or None,
    )
