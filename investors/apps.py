from django.apps import AppConfig
from django.db import DatabaseError
from django.db.models.signals import post_migrate


def _seed_finance_groups(sender, **kwargs):
    from .roles import ensure_expense_categories, ensure_finance_groups

    try:
        ensure_finance_groups()
        ensure_expense_categories()
    except DatabaseError:
        pass  # a partial migrate; `python manage.py setup_roles` can be run later


class InvestorsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "investors"

    def ready(self):
        post_migrate.connect(_seed_finance_groups, sender=self, dispatch_uid="mihl_seed_finance_groups")
