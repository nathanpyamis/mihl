from django.core.paginator import Paginator
from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.audit import audit
from accounts.permissions import feed_required, news_poster_required
from careers.models import Vacancy
from investors.models import NewsPost

from .forms import NewsPostForm


def feed_items(user, kind="all"):
    """News, notices and openings for this user, newest first.

    Each item is a dict: type ("news" or "opening"), object, when, poster (a name; "MIHL" if unknown).
    """
    items = []
    if kind in ("all", "news"):
        posts = NewsPost.objects.filter(is_published=True, published_at__lte=timezone.now()).select_related("author")
        if not (user.is_approved_investor or user.has_staff_role):
            posts = posts.exclude(kind__in=NewsPost.INVESTOR_ONLY_KINDS)
        for post in posts:
            items.append({"type": "news", "object": post, "when": post.published_at, "poster": _name(post.author)})
    if kind in ("all", "openings"):
        if user.has_staff_role:
            audience = None  # staff see every audience
        else:
            audience = "investor" if user.is_approved_investor else "job"
        for opening in Vacancy.open_vacancies(audience).select_related("department", "posted_by"):
            items.append({"type": "opening", "object": opening, "when": opening.created_at, "poster": _name(opening.posted_by)})
    items.sort(key=lambda item: item["when"], reverse=True)
    return items


def _name(user):
    return (user.get_full_name() or user.email) if user else "MIHL"


@feed_required
def feed(request):
    kind = request.GET.get("show", "all")
    if kind not in ("all", "openings", "news"):
        kind = "all"
    current = Paginator(feed_items(request.user, kind), 10).get_page(request.GET.get("page"))
    return render(request, "feed/feed.html", {
        "page": current, "show": kind, "can_apply": request.user.is_approved_applicant,
    })


@news_poster_required
def post_news(request):
    form = NewsPostForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        post = form.save(commit=False)
        post.author = request.user
        post.is_published = True
        post.published_at = timezone.now()
        post.save()
        audit(request, "news_posted", f"news {post.pk}")
        messages.success(request, "Posted to the feed.")
        return redirect("feed")
    return render(request, "feed/post_news.html", {"form": form})
