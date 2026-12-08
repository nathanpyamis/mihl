from django.urls import path

from . import views

urlpatterns = [
    path("feed/", views.feed, name="feed"),
    path("feed/post/", views.post_news, name="post_news"),
]
