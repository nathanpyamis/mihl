"""Creates the role groups and the member categories. Safe to run any number of times."""
from django.contrib.auth.models import Group

from .models import LEGACY_REVIEW_GROUP, REVIEW_GROUP, ROLE_GROUPS


def ensure_groups():
    legacy = Group.objects.filter(name=LEGACY_REVIEW_GROUP).first()
    if legacy and not Group.objects.filter(name__iexact=REVIEW_GROUP).exists():
        legacy.name = REVIEW_GROUP  # keep the members of the old "Review Committee" group
        legacy.save()
    created = []
    for name in ROLE_GROUPS:
        group, was_created = Group.objects.get_or_create(name=name) if not Group.objects.filter(name__iexact=name).exists() else (None, False)
        if was_created:
            created.append(name)
    return created


def setup_roles():
    from applications.categories import ensure_categories

    from investors.roles import ensure_expense_categories, ensure_finance_groups

    created = ensure_groups()
    ensure_finance_groups()
    ensure_expense_categories()
    return created, ensure_categories()
