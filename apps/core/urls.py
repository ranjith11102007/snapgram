from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home_feed, name="home"),
    path("welcome/", views.landing_page, name="landing"),
    path("health/", views.health_check, name="health"),
]
