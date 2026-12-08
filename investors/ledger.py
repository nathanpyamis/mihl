"""Rules that keep the money records trustworthy.

- Ledger records can never be deleted (not from code, not from the admin).
- Amounts that have been approved cannot be edited. A change is proposed by one person (the maker)
  and approved by a different person (the checker).
- Nothing in here talks to the web. It only protects the data.
"""
from django.db import models


class LedgerLocked(Exception):
    """Raised when code tries to delete or silently change a protected money record."""


class ApprovalError(Exception):
    """Raised when a maker-checker step is not allowed (wrong state, or the same person tried to do both steps)."""


class LockedQuerySet(models.QuerySet):
    def delete(self):
        raise LedgerLocked("Money records cannot be deleted. Add a reversing entry instead.")

    delete.alters_data = True
    delete.queryset_only = True


class LedgerModel(models.Model):
    """Base for records that make up the books. `delete()` is switched off."""

    objects = models.Manager.from_queryset(LockedQuerySet)()

    class Meta:
        abstract = True

    def delete(self, *args, **kwargs):
        raise LedgerLocked("Money records cannot be deleted. Add a reversing entry instead.")

    delete.alters_data = True


def require_different_people(maker, checker, what="This"):
    """The person who prepared a change may not be the person who approves it."""
    if maker is None or checker is None:
        raise ApprovalError(f"{what} needs a named maker and a named checker.")
    if maker.pk == checker.pk:
        raise ApprovalError(f"{what} was prepared by you. A different person must approve it.")
