from django.urls import path

from . import views

urlpatterns = [
    path("jobs/", views.job_board, name="job_board"),
    path("jobs/<int:pk>/", views.vacancy_detail, name="vacancy_detail"),
    path("jobs/applications/", views.my_applications, name="my_applications"),
    path("jobs/profile/", views.member_profile, name="member_profile"),
    path("control/openings/", views.openings_manage, name="openings_manage"),
    path("control/openings/new/", views.opening_create, name="opening_create"),
    path("control/openings/<int:pk>/", views.opening_edit, name="opening_edit"),
    path("control/ats/", views.ats_pipeline, name="ats_pipeline"),
    path("control/ats/<int:pk>/", views.ats_detail, name="ats_detail"),
]
