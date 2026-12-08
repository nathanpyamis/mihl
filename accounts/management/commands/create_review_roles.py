from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Old name of setup_roles. Kept so existing instructions still work."

    def handle(self, *args, **options):
        call_command("setup_roles")
