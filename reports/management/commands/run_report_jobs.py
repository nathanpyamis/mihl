import time

from django.core.management.base import BaseCommand

from reports.jobs import run_pending


class Command(BaseCommand):
    help = "Run queued report jobs (finance snapshots and PDF reports). Use --loop to keep running as a small worker."

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="Check for new jobs every few seconds until stopped.")
        parser.add_argument("--every", type=int, default=5, help="Seconds between checks with --loop.")

    def handle(self, *args, **options):
        if not options["loop"]:
            self.stdout.write(f"{run_pending()} job(s) run.")
            return
        self.stdout.write("Waiting for report jobs. Press Ctrl+C to stop.")
        try:
            while True:
                if run_pending():
                    self.stdout.write("Jobs finished.")
                time.sleep(options["every"])
        except KeyboardInterrupt:
            self.stdout.write("Stopped.")
