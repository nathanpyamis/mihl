from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render

from . import dashboard_data
from .forms import FORM_FOR_TYPE, ReviewForm, document_formset_class
from .models import Application, Document, Review, required_doc_types
from accounts.audit import audit

from .permissions import can_view_documents, reviewer_required
from .services import record_review

DOC_PREFIX = "docs"


@login_required
def dashboard(request):
    context = dashboard_data.build(request.user, request.GET.get("range", "all"))
    return render(request, "applications/dashboard.html", context)


@login_required
def choose_type(request):
    if Application.objects.filter(applicant=request.user).exists():
        messages.info(request, "You have already applied. You can follow your application here.")
        return redirect("application_detail")
    return render(request, "applications/choose_type.html", {"types": Application.Type.choices})


def _required_help(application_type):
    if application_type == Application.Type.JOB:
        return "Your resume and your cover letter."
    return ("Proof of funds (bank statement). Companies must also upload their company profile, "
            "IPA certificate and certificate of business or company name. You can add other supporting documents.")


def _clean_kind(kind):
    if kind not in FORM_FOR_TYPE:
        raise Http404
    return kind


@login_required
def apply(request, kind):
    kind = _clean_kind(kind)
    if Application.objects.filter(applicant=request.user).exists():
        messages.info(request, "You have already applied.")
        return redirect("application_detail")

    form_class = FORM_FOR_TYPE[kind]
    FormSet = document_formset_class(extra=5 if kind == 'investor' else 2, application_type=kind)
    instance = Application(applicant=request.user, application_type=kind)

    if request.method == "POST":
        form = form_class(request.POST, instance=instance)
        formset = FormSet(request.POST, request.FILES, instance=instance, prefix=DOC_PREFIX)
        form_ok = form.is_valid()
        if form_ok:
            formset.required_types = required_doc_types(kind, form.cleaned_data.get("investor_type"))
        docs_ok = formset.is_valid()
        if form_ok and docs_ok:
            with transaction.atomic():
                application = form.save(commit=False)
                application.status = Application.Status.SUBMITTED
                application.save()
                form.save_m2m()
                formset.instance = application
                formset.save()
            messages.success(request, "Application submitted. The review committee will look at it soon.")
            return redirect("application_detail")
    else:
        form = form_class(instance=instance, initial={"full_name": request.user.get_full_name()})
        formset = FormSet(instance=instance, prefix=DOC_PREFIX)

    return render(request, "applications/form.html", {
        "form": form, "formset": formset, "kind_label": Application.Type(kind).label,
        "required_help": _required_help(kind), "editing": False,
    })


@login_required
def edit(request):
    application = get_object_or_404(Application, applicant=request.user)
    if not application.is_editable:
        messages.error(request, "This application can’t be changed while it is under review.")
        return redirect("application_detail")

    form_class = FORM_FOR_TYPE[application.application_type]
    FormSet = document_formset_class(extra=2, application_type=application.application_type)

    if request.method == "POST":
        form = form_class(request.POST, instance=application)
        formset = FormSet(request.POST, request.FILES, instance=application, prefix=DOC_PREFIX)
        form_ok = form.is_valid()
        if form_ok:
            formset.required_types = required_doc_types(application.application_type, form.cleaned_data.get("investor_type"))
        docs_ok = formset.is_valid()
        if form_ok and docs_ok:
            with transaction.atomic():
                saved = form.save(commit=False)
                if saved.status == Application.Status.INFO_REQUESTED:
                    saved.status = Application.Status.SUBMITTED
                    saved.round += 1
                saved.save()
                form.save_m2m()
                formset.save()
            messages.success(request, "Your changes were saved.")
            return redirect("application_detail")
    else:
        form = form_class(instance=application)
        formset = FormSet(instance=application, prefix=DOC_PREFIX)

    return render(request, "applications/form.html", {
        "form": form, "formset": formset, "kind_label": application.get_application_type_display(),
        "required_help": _required_help(application.application_type), "editing": True,
    })


@login_required
def application_detail(request):
    application = Application.objects.filter(applicant=request.user).first()
    if application is None:
        return redirect("choose_type")
    notes = application.reviews.exclude(message_to_applicant="").order_by("-updated_at")
    return render(request, "applications/detail.html", {
        "application": application,
        "documents": application.documents.all(),
        "notes": notes,
    })


@login_required
def document_download(request, pk):
    document = get_object_or_404(Document.objects.select_related("application"), pk=pk)
    if not can_view_documents(request.user, document.application):
        raise PermissionDenied
    if not document.file:
        raise Http404
    audit(request, "document_download", f"application document {document.pk}")
    return FileResponse(
        document.file.open("rb"),
        content_type="application/pdf",
        filename=document.original_name or f"document-{document.pk}.pdf",
    )


@reviewer_required
def review_queue(request):
    approvals = Count("reviews", filter=Q(reviews__decision=Review.Decision.APPROVE, reviews__round=F("round")))
    queryset = Application.objects.select_related("applicant").annotate(approval_count=approvals)

    status = request.GET.get("status", "open")
    kind = request.GET.get("type", "")
    if status == "open":
        queryset = queryset.filter(status__in=Application.REVIEWABLE_STATUSES)
    elif status in Application.Status.values:
        queryset = queryset.filter(status=status)
    if kind in Application.Type.values:
        queryset = queryset.filter(application_type=kind)

    page = Paginator(queryset.order_by("created_at"), 20).get_page(request.GET.get("page"))
    return render(request, "applications/review_queue.html", {
        "page": page,
        "status": status,
        "kind": kind,
        "statuses": Application.Status.choices,
        "types": Application.Type.choices,
    })


@reviewer_required
def review_detail(request, pk):
    application = get_object_or_404(Application.objects.select_related("applicant"), pk=pk)
    if application.applicant_id == request.user.pk:
        raise PermissionDenied("You cannot review your own application.")

    my_vote = Review.objects.filter(application=application, reviewer=request.user, round=application.round).first()
    form = ReviewForm(request.POST or None, instance=my_vote)

    if request.method == "POST" and application.is_reviewable and form.is_valid():
        try:
            updated = record_review(
                application, request.user,
                form.cleaned_data["decision"], form.cleaned_data["comment"], form.cleaned_data["message_to_applicant"],
            )
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
        else:
            messages.success(request, f"Vote saved. Status: {updated.get_status_display()}.")
            return redirect("review_detail", pk=application.pk)

    reviews = application.reviews.select_related("reviewer").order_by("-round", "-updated_at")
    return render(request, "applications/review_detail.html", {
        "application": application,
        "documents": application.documents.all(),
        "reviews": reviews,
        "form": form,
        "approvals_required": settings.REVIEW_APPROVALS_REQUIRED,
    })
