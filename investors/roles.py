"""Finance groups for the maker-checker rule. Safe to run any number of times."""
from django.contrib.auth.models import Group, Permission

MAKERS = "Finance makers"
CHECKERS = "Finance checkers"

MAKER_PERMS = [
    "add_holding", "change_holding", "view_holding", "submit_valuation",
    "view_deposit", "change_deposit", "submit_deposit",
    "add_commitment", "change_commitment", "view_commitment", "add_capitalcall", "change_capitalcall", "view_capitalcall",
    "add_portfoliosnapshot", "view_portfoliosnapshot", "view_valuationrecord", "view_financesnapshot",
    "add_expense", "change_expense", "view_expense", "submit_expense", "view_expensecategory",
]
CHECKER_PERMS = [
    "view_holding", "view_deposit", "view_commitment", "view_capitalcall", "view_portfoliosnapshot",
    "view_valuationrecord", "view_financesnapshot", "approve_valuation", "approve_deposit", "view_expense", "view_expensecategory", "approve_expense",
]


def ensure_finance_groups():
    """Create the two groups and attach whichever permissions exist yet. Returns the groups' names."""
    out = []
    for name, codenames in ((MAKERS, MAKER_PERMS), (CHECKERS, CHECKER_PERMS)):
        group, _ = Group.objects.get_or_create(name=name)
        group.permissions.set(Permission.objects.filter(content_type__app_label="investors", codename__in=codenames))
        out.append(name)
    return out


DEFAULT_EXPENSE_CATEGORIES = [
    "Salaries and wages", "Travel and accommodation", "Office and rent", "Professional fees", "Project costs",
    "Utilities and communications", "Vehicles and fuel", "Insurance and licences", "Other",
]


def ensure_expense_categories():
    """Create the starting list of expense categories. Existing ones are left alone, so edits in the admin stick."""
    from .models import ExpenseCategory

    if ExpenseCategory.objects.exists():
        return 0
    for order, name in enumerate(DEFAULT_EXPENSE_CATEGORIES, start=1):
        ExpenseCategory.objects.create(name=name, sort_order=order * 10)
    return len(DEFAULT_EXPENSE_CATEGORIES)
