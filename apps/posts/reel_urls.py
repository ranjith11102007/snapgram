from django.urls import path

from . import views

app_name = "reels"

urlpatterns = [
    path("", views.reels_feed, name="feed"),
    path("new/", views.reel_create, name="create"),
]
