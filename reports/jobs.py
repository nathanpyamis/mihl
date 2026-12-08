"""Background report jobs, with no broker and no extra services (the system must run offline).

A button press creates a ReportJob row and starts a worker thread, so the page returns at once.
If the server restarts mid-job, `python manage.py run_report_jobs` (cron or a service) picks the job up.
"""
import threading
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import close_old_connections
from django.utils import timezone

from investors.models import FinanceSnapshot, ReportJob

from .board_pdf import build_board_pdf
from .finance import freeze_snapshot, live_figures, snapshot_figures

STALE_AFTER = timedelta(minutes=15)


def enqueue(kind, user):
    return ReportJob.objects.create(kind=kind, requested_by=user)


def start_in_background(job_id):
    """Run the job on a worker thread. Turned off with MIHL_BACKGROUND_REPORTS = False (the tests do this)."""
    if not getattr(settings, "MIHL_BACKGROUND_REPORTS", True):
        return None

    def work():
        close_old_connections()
        try:
            run(job_id)
        finally:
            close_old_connections()

    thread = threading.Thread(target=work, name=f"report-job-{job_id}", daemon=True)
    thread.start()
    return thread


def run(job_id):
    """Do one job. Safe to call twice: only the caller that moves it from queued to running does the work."""
    claimed = ReportJob.objects.filter(pk=job_id, status=ReportJob.Status.QUEUED).update(
        status=ReportJob.Status.RUNNING, started_at=timezone.now()
    )
    if not claimed:
        return False
    job = ReportJob.objects.select_related("requested_by").get(pk=job_id)
    try:
        if job.kind == ReportJob.Kind.FREEZE:
            snap, created = freeze_snapshot(user=job.requested_by, source=FinanceSnapshot.Source.MANUAL)
            job.snapshot = snap
            job.filename = "" if created else "A snapshot for today already existed, so nothing changed."
        else:
            _board_pdf(job)
        job.status = ReportJob.Status.DONE
    except Exception as exc:  # noqa: BLE001 - the job must record any failure, not crash the thread
        job.status, job.error = ReportJob.Status.FAILED, f"{type(exc).__name__}: {exc}"[:500]
    job.finished_at = timezone.now()
    job.save()
    return True


def _board_pdf(job):
    today = timezone.localdate()
    snaps = list(FinanceSnapshot.objects.order_by("period_end"))
    figures = live_figures()
    history = [(s.period_end, snapshot_figures(s)["value"]) for s in snaps]
    if not history or history[-1][0] < today:
        history.append((today, figures["value"]))
    who = job.requested_by.get_full_name() or job.requested_by.email if job.requested_by else ""
    pdf = build_board_pdf(figures, history, today, "Live figures from the books", f"Requested by {who}." if who else "")
    job.filename = f"mihl-finance-report-{today.isoformat()}.pdf"
    job.file.save(job.filename, ContentFile(pdf), save=False)


def run_pending():
    """Run every queued job, and re-queue jobs that were left 'running' by a stopped server."""
    ReportJob.objects.filter(status=ReportJob.Status.RUNNING, started_at__lt=timezone.now() - STALE_AFTER).update(
        status=ReportJob.Status.QUEUED
    )
    done = 0
    for pk in list(ReportJob.objects.filter(status=ReportJob.Status.QUEUED).values_list("pk", flat=True)):
        done += bool(run(pk))
    return done
