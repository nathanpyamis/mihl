"""One-time upgrade of the investors tables in an OLD database, keeping every row.

Use it when `makemigrations investors` made a fresh 0001_initial but `migrate` says
"No migrations to apply" and the finance pages fail with "no such column".
It backs up the database, sets the old investors tables aside, lets Django create the new ones,
copies every row across (encrypted values are copied untouched) and removes the set-aside tables.
"""
import shutil
import time

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

# Parents first, so rows are copied in an order that respects the foreign keys.
TABLES = [
    "investors_commitment", "investors_capitalcall", "investors_holding", "investors_portfoliosnapshot",
    "investors_deposit", "investors_vaultdocument", "investors_newspost",
]
# Columns that are required in the new tables but did not exist in the old ones.
NEW_REQUIRED = {"investors_holding": {"approval": "approved", "proposal_note": ""}}


def columns(cursor, table):
    cursor.execute(f'PRAGMA table_info("{table}")')
    return [row[1] for row in cursor.fetchall()]


def table_exists(cursor, table):
    cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=%s", [table])
    return cursor.fetchone() is not None


def set_old_tables_aside(cursor):
    """Rename each old table to old_<name> and drop its indexes (index names are global in SQLite)."""
    moved = []
    for table in TABLES:
        if not table_exists(cursor, table):
            continue
        cursor.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name=%s AND sql IS NOT NULL", [table])
        for (index,) in cursor.fetchall():
            cursor.execute(f'DROP INDEX "{index}"')
        cursor.execute(f'ALTER TABLE "{table}" RENAME TO "old_{table}"')
        moved.append(table)
    return moved


def copy_rows(cursor, moved):
    report = {}
    for table in TABLES:
        if table not in moved:
            continue
        old, new = columns(cursor, f"old_{table}"), columns(cursor, table)
        shared = [c for c in new if c in old]
        extra = {c: v for c, v in NEW_REQUIRED.get(table, {}).items() if c not in old}
        names = shared + list(extra)
        select = ", ".join([f'"{c}"' for c in shared] + ["%s"] * len(extra))
        cursor.execute(
            f'INSERT INTO "{table}" ({", ".join(chr(34) + c + chr(34) for c in names)}) SELECT {select} FROM "old_{table}"',
            list(extra.values()),
        )
        cursor.execute(f'SELECT COUNT(*) FROM "old_{table}"')
        before = cursor.fetchone()[0]
        cursor.execute(f'SELECT COUNT(*) FROM "{table}"')
        after = cursor.fetchone()[0]
        if before != after:
            raise CommandError(f"{table}: {before} rows before, {after} after. Nothing was removed; restore the backup.")
        report[table] = after
    return report


class Command(BaseCommand):
    help = "Rebuild the investors tables with the new finance columns and keep all existing rows (SQLite)."

    def handle(self, *args, **options):
        if connection.vendor != "sqlite":
            raise CommandError("This helper is for SQLite databases only.")
        cursor = connection.cursor()
        if not table_exists(cursor, "investors_holding"):
            raise CommandError("There is no investors_holding table. Run `python manage.py migrate` instead.")
        if "approval" in columns(cursor, "investors_holding"):
            self.stdout.write("The investors tables already have the finance columns. Nothing to do.")
            return

        path = settings.DATABASES["default"]["NAME"]
        backup = f"{path}.before-finance-{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.copy2(path, backup)
        self.stdout.write(f"Backup written: {backup}")

        cursor.execute("PRAGMA foreign_keys=OFF")
        moved = set_old_tables_aside(cursor)
        cursor.execute("DELETE FROM django_migrations WHERE app='investors'")
        call_command("migrate", "investors", verbosity=0)
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=OFF")
        report = copy_rows(cursor, moved)
        for table in moved:
            cursor.execute(f'DROP TABLE "old_{table}"')
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA foreign_key_check")
        problems = cursor.fetchall()
        for table, count in report.items():
            self.stdout.write(f"  {table}: {count} row(s) kept")
        if problems:
            self.stdout.write(self.style.WARNING(f"{len(problems)} foreign key warning(s): {problems[:5]}"))
        self.stdout.write(self.style.SUCCESS("Done. Existing holdings are marked approved. Now run: python manage.py setup_roles"))
