from django.urls import path

from . import views

urlpatterns = [path("control/", views.control_home, name="control_home")]
