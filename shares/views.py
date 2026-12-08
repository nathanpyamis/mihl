import os

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.staticfiles import finders
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.audit import audit
from reports.exports import download

from .forms import FORM_FOR_KIND, DecisionForm
from .models import ShareApplication
from .pdfform import build_form_pdf
from .permissions import can_view, share_decider_required, share_viewer_required

FOOTNOTE = ("Please fill out the application form for approval before doing any payment. Account Name and Number "
            "will be given at the office once your application is successful. Thank you for your business!")


@login_required
def share_start(request):
    return render(request, "shares/start.html", {"my_count": request.user.share_applications.count()})


@login_required
def my_shares(request):
    return render(request, "shares/mine.html", {"applications": request.user.share_applications.all()})


def _kind(kind):
    if kind not in FORM_FOR_KIND:
        raise Http404
    return kind


@login_required
def share_apply(request, kind):
    kind = _kind(kind)
    instance = ShareApplication(applicant=request.user, kind=kind)
    form = FORM_FOR_KIND[kind](
        request.POST or None, instance=instance,
        initial={"email": request.user.email, "full_name": request.user.get_full_name() if kind == "personal" else ""},
    )
    if request.method == "POST" and form.is_valid():
        share = form.save()
        audit(request, "share_application_submitted", share.reference)
        messages.success(request, "Application sent to the Board. Do not pay until it is approved.")
        return redirect("share_detail", pk=share.pk)
    return render(request, "shares/form.html", {"form": form, "kind": kind, "editing": False, "label": ShareApplication.Kind(kind).label})


@login_required
def share_edit(request, pk):
    share = get_object_or_404(ShareApplication, pk=pk, applicant=request.user)
    if not share.is_editable:
        messages.error(request, "This application can’t be changed once the Board has decided.")
        return redirect("share_detail", pk=pk)
    form = FORM_FOR_KIND[share.kind](request.POST or None, instance=share)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request, "share_application_edited", share.reference)
        messages.success(request, "Your changes were saved.")
        return redirect("share_detail", pk=pk)
    return render(request, "shares/form.html", {"form": form, "kind": share.kind, "editing": True, "label": share.get_kind_display()})


@login_required
def share_detail(request, pk):
    share = get_object_or_404(ShareApplication.objects.select_related("applicant", "decided_by"), pk=pk)
    if not can_view(request.user, share):
        raise PermissionDenied
    if share.applicant_id != request.user.pk:
        audit(request, "share_application_viewed", share.reference)
    return render(request, "shares/detail.html", {
        "share": share, "rows": share.detail_rows(),
        "decision_form": DecisionForm() if request.user.is_board and share.status == "submitted" else None,
        "can_decide": request.user.is_board,
    })


@share_decider_required
def share_decide(request, pk):
    share = get_object_or_404(ShareApplication, pk=pk)
    if request.method != "POST":
        return redirect("share_detail", pk=pk)
    action = request.POST.get("action")
    if action == "payment":
        if share.status != ShareApplication.Status.APPROVED:
            messages.error(request, "Only approved applications can be marked as paid.")
        else:
            share.status = ShareApplication.Status.COMPLETED
            share.payment_confirmed_at = timezone.now()
            share.save(update_fields=["status", "payment_confirmed_at", "updated_at"])
            audit(request, "share_payment_confirmed", share.reference)
            messages.success(request, "Payment recorded.")
        return redirect("share_detail", pk=pk)
    if share.status != ShareApplication.Status.SUBMITTED:
        messages.error(request, "This application has already been decided.")
        return redirect("share_detail", pk=pk)
    form = DecisionForm(request.POST)
    if not form.is_valid():
        return render(request, "shares/detail.html", {
            "share": share, "rows": share.detail_rows(), "decision_form": form, "can_decide": True,
        })
    approved = form.cleaned_data["decision"] == "approve"
    share.status = ShareApplication.Status.APPROVED if approved else ShareApplication.Status.DISAPPROVED
    share.decided_by, share.decided_at = request.user, timezone.now()
    share.decision_note = form.cleaned_data["note"].strip()
    share.save()
    audit(request, "share_application_decided", f"{share.reference} {share.status}")
    messages.success(request, "Decision recorded.")
    return redirect("share_detail", pk=pk)


def _official_rows(share):
    decided = share.decided_at and timezone.localtime(share.decided_at)
    if share.status == ShareApplication.Status.DISAPPROVED:
        verdict = "Not approved"
    elif share.status in (ShareApplication.Status.APPROVED, ShareApplication.Status.COMPLETED):
        verdict = "Approved"
    else:
        verdict = ""
    signer = ""
    if share.status in (ShareApplication.Status.APPROVED, ShareApplication.Status.COMPLETED) and share.decided_by:
        signer = f"Approved electronically by {share.decided_by.get_full_name() or share.decided_by.email} (Board)"
    return [
        ("Approved or disapproved by MIHL:", verdict),
        ("Signature of Chairman if approved:", signer),
        ("Date of approval granted:", decided.strftime("%d %B %Y") if decided and verdict == "Approved" else ""),
    ]


@login_required
def share_pdf(request, pk):
    share = get_object_or_404(ShareApplication.objects.select_related("decided_by"), pk=pk)
    if not can_view(request.user, share):
        raise PermissionDenied
    audit(request, "share_form_downloaded", share.reference)
    heading = "Type 2: GROUP/ENTERPRISE PURCHASE" if share.is_group else "Type 1: PERSONAL PURCHASE"
    data = build_form_pdf(
        share.reference, heading, share.detail_rows(), _official_rows(share), settings.MIHL_FORM_CONTACT,
        share.created_at.year, FOOTNOTE, finders.find("img/logo.png"),
    )
    response = HttpResponse(data, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{share.reference}.pdf"'
    response["Cache-Control"] = "no-store"
    return response


REGISTER_HEADER = ["Reference", "Applicant", "Type", "Email", "Phone", "Shares", "Total value (K)", "Payment date",
                   "Status", "Submitted", "Decided by", "Decision date"]


def _register_row(s):
    return [
        s.reference, s.display_name, s.get_kind_display(), s.email, s.phone, s.number_of_shares, f"{s.total_value:.2f}",
        s.payment_date.isoformat(), s.get_status_display(), s.created_at.strftime("%Y-%m-%d"),
        (s.decided_by.get_full_name() or s.decided_by.email) if s.decided_by else "",
        timezone.localtime(s.decided_at).strftime("%Y-%m-%d") if s.decided_at else "",
    ]


@share_viewer_required
def share_register(request):
    status = request.GET.get("status", "")
    kind = request.GET.get("kind", "")
    found = ShareApplication.objects.select_related("applicant", "decided_by")
    if status in ShareApplication.Status.values:
        found = found.filter(status=status)
    if kind in ShareApplication.Kind.values:
        found = found.filter(kind=kind)
    people = list(found)
    fmt = request.GET.get("download")
    if fmt in ("csv", "pdf"):
        audit(request, "share_register_download", f"{fmt}: status={status or 'all'} kind={kind or 'all'} ({len(people)})")
        label = f"Status: {dict(ShareApplication.Status.choices).get(status, 'all')}. Type: {dict(ShareApplication.Kind.choices).get(kind, 'all')}."
        return download(
            fmt, "mihl-share-applications", "Morobe Investment Holdings Limited: share applications", label,
            REGISTER_HEADER, [_register_row(s) for s in people],
            f"Generated by {request.user.get_full_name() or request.user.email}.",
        )
    counts = {row["status"]: row["n"] for row in ShareApplication.objects.values("status").annotate(n=Count("id"))}
    query = request.GET.copy()
    query.pop("download", None)
    return render(request, "shares/register.html", {
        "applications": people, "status": status, "kind": kind, "statuses": ShareApplication.Status.choices,
        "kinds": ShareApplication.Kind.choices, "counts": counts, "query": query.urlencode(),
        "total_shares": sum(s.number_of_shares for s in people),
        "total_value": sum((s.total_value for s in people), 0),
    })
