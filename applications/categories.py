from django.utils.text import slugify


def ensure_categories():
    """Create one category per line of business on the About page. Returns how many were new."""
    from pages.content import ACTIVITIES

    from .models import Category

    new = 0
    for order, (_code, title, _text) in enumerate(ACTIVITIES, start=1):
        _, created = Category.objects.get_or_create(
            slug=slugify(title)[:80], defaults={"name": title, "sort_order": order}
        )
        new += created
    return new
