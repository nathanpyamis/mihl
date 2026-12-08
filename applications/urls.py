from django.urls import path

from . import views

urlpatterns = [
    path("dashboard/", views.dashboard, name="dashboard"),
    path("apply/", views.choose_type, name="choose_type"),
    path("apply/<str:kind>/", views.apply, name="apply"),
    path("application/", views.application_detail, name="application_detail"),
    path("application/edit/", views.edit, name="application_edit"),
    path("documents/<int:pk>/", views.document_download, name="document_download"),
    path("review/", views.review_queue, name="review_queue"),
    path("review/<int:pk>/", views.review_detail, name="review_detail"),
]
