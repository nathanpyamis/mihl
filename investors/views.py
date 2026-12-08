from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.audit import audit
from accounts.permissions import feed_required

from .forms import DepositForm
from .models import Deposit, NewsPost, VaultDocument
from .permissions import investor_required
from .services import commitment_summary, portfolio_summary


@investor_required
def investor_dashboard(request):
    summary = portfolio_summary(request.user)
    funding = commitment_summary(request.user)
    return render(request, "investors/dashboard.html", {
        "s": summary,
        "outstanding": funding["total_outstanding"],
        "meetings": NewsPost.objects.filter(
            is_published=True, kind=NewsPost.Kind.MEETING, meeting_at__gte=timezone.now()
        ).order_by("meeting_at")[:3],
    })


def _visible_documents(user):
    return VaultDocument.objects.filter(Q(investor=user) | Q(investor__isnull=True))


@investor_required
def vault(request):
    documents = _visible_documents(request.user)
    category = request.GET.get("category", "")
    if category in VaultDocument.Category.values:
        documents = documents.filter(category=category)
    return render(request, "investors/vault.html", {
        "documents": documents, "category": category, "categories": VaultDocument.Category.choices,
    })


@investor_required
def vault_download(request, pk):
    document = get_object_or_404(_visible_documents(request.user), pk=pk)
    audit(request, "vault_download", f"vault document {document.pk}")
    return FileResponse(document.file.open("rb"), content_type="application/pdf", filename=f"{document.title}.pdf")


@investor_required
def capital(request):
    form = DepositForm(request.POST or None, request.FILES or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        deposit = form.save(commit=False)
        deposit.investor = request.user
        deposit.save()
        audit(request, "deposit_submitted", f"deposit {deposit.pk}")
        messages.success(request, "Deposit recorded. MIHL will confirm it when the payment arrives.")
        return redirect("capital")
    funding = commitment_summary(request.user)
    return render(request, "investors/capital.html", {
        "funding": funding, "form": form,
        "deposits": Deposit.objects.filter(investor=request.user).select_related("commitment"),
        "instructions": settings.MIHL_DEPOSIT_INSTRUCTIONS,
    })


@investor_required
def deposit_proof(request, pk):
    deposit = get_object_or_404(Deposit, pk=pk, investor=request.user)
    if not deposit.proof:
        raise Http404
    audit(request, "deposit_proof_download", f"deposit {deposit.pk}")
    return FileResponse(deposit.proof.open("rb"), content_type="application/pdf", filename=f"deposit-{deposit.pk}-proof.pdf")


@investor_required
def news(request):
    posts = NewsPost.objects.filter(is_published=True, published_at__lte=timezone.now())
    kind = request.GET.get("kind", "")
    if kind in NewsPost.Kind.values:
        posts = posts.filter(kind=kind)
    upcoming = NewsPost.objects.filter(
        is_published=True, kind=NewsPost.Kind.MEETING, meeting_at__gte=timezone.now()
    ).order_by("meeting_at")
    page = Paginator(posts, 10).get_page(request.GET.get("page"))
    return render(request, "investors/news.html", {
        "page": page, "kind": kind, "kinds": NewsPost.Kind.choices, "upcoming": upcoming,
    })


@feed_required
def news_attachment(request, pk):
    post = get_object_or_404(NewsPost, pk=pk, is_published=True)
    user = request.user
    if post.kind in NewsPost.INVESTOR_ONLY_KINDS and not (user.is_approved_investor or user.has_staff_role):
        raise PermissionDenied
    if not post.attachment:
        raise Http404
    audit(request, "news_attachment_download", f"news {post.pk}")
    return FileResponse(post.attachment.open("rb"), content_type="application/pdf", filename=f"{post.title}.pdf")
