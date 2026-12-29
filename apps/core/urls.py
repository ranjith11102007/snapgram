from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home_feed, name="home"),
    path("create/", views.create_choice, name="create_choice"),
    path("welcome/", views.landing_page, name="landing"),
    path("reports/post/<int:pk>/", views.report_post, name="report_post"),
    path("reports/user/<str:username>/", views.report_user, name="report_user"),
    path("health/", views.health_check, name="health"),
]
