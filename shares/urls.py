from django.urls import path

from . import views

urlpatterns = [
    path("shares/", views.my_shares, name="my_shares"),
    path("shares/apply/", views.share_start, name="share_start"),
    path("shares/apply/<str:kind>/", views.share_apply, name="share_apply"),
    path("shares/register/", views.share_register, name="share_register"),
    path("shares/<int:pk>/", views.share_detail, name="share_detail"),
    path("shares/<int:pk>/edit/", views.share_edit, name="share_edit"),
    path("shares/<int:pk>/decide/", views.share_decide, name="share_decide"),
    path("shares/<int:pk>/form.pdf", views.share_pdf, name="share_pdf"),
]
