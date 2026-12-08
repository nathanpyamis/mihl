from django.apps import AppConfig
from django.db import DatabaseError
from django.db.models.signals import post_migrate


def _seed_defaults(sender, **kwargs):
    """After migrations: make sure the role groups and member categories exist."""
    from .roles import setup_roles

    try:
        setup_roles()
    except DatabaseError:
        # A partial migrate (tables not there yet). `python manage.py setup_roles` can be run later.
        pass


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"

    def ready(self):
        from . import signals  # noqa: F401

        # post_migrate for this app runs after all migrations have been applied.
        post_migrate.connect(_seed_defaults, sender=self, dispatch_uid="mihl_seed_defaults")
