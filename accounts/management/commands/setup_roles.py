from django.core.management.base import BaseCommand

from accounts.roles import setup_roles


class Command(BaseCommand):
    help = 'Create the "Reviewers", "Recruiters" and "Board" groups and the member categories (safe to repeat).'

    def handle(self, *args, **options):
        groups, categories = setup_roles()
        self.stdout.write(self.style.SUCCESS(f"New groups: {', '.join(groups) or 'none (already there)'}"))
        self.stdout.write(self.style.SUCCESS(f"New categories: {categories}"))
        self.stdout.write("Next: in /admin/ open Users, pick a user and add them to a group.")
