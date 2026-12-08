from django.urls import path

from . import views

urlpatterns = [
    path("investor/", views.investor_dashboard, name="investor_dashboard"),
    path("investor/vault/", views.vault, name="vault"),
    path("investor/vault/<int:pk>/", views.vault_download, name="vault_download"),
    path("investor/capital/", views.capital, name="capital"),
    path("investor/capital/proof/<int:pk>/", views.deposit_proof, name="deposit_proof"),
    path("investor/news/", views.news, name="news"),
    path("investor/news/<int:pk>/attachment/", views.news_attachment, name="news_attachment"),
]
