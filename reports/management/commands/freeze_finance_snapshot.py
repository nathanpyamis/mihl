from django.core.management.base import BaseCommand

from reports.finance import freeze_snapshot


class Command(BaseCommand):
    help = "Freeze today's Board finance figures. Run it at each month end (cron). Safe to repeat: a frozen day never changes."

    def handle(self, *args, **options):
        snap, created = freeze_snapshot()
        self.stdout.write(self.style.SUCCESS(
            f"Snapshot for {snap.period_end} {'frozen' if created else 'already existed, left unchanged'}."
        ))
