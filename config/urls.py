from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("pages.urls")),
    path("", include("accounts.urls")),
    path("", include("applications.urls")),
    path("", include("investors.urls")),
    path("", include("careers.urls")),
    path("", include("feed.urls")),
    path("", include("reports.urls")),
    path("", include("shares.urls")),
    path("", include("control.urls")),
]
