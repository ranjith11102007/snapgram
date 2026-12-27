from django.urls import path

from . import views

app_name = "social"

urlpatterns = [
    path(
        "discover/",
        views.user_search,
        name="user_search",
    ),
    path(
        "u/<str:username>/",
        views.profile_detail,
        name="profile_detail",
    ),
    path(
        "u/<str:username>/card/",
        views.profile_card,
        name="profile_card",
    ),
    path(
        "u/<str:username>/follow/",
        views.toggle_follow,
        name="toggle_follow",
    ),
    path(
        "u/<str:username>/followers/",
        views.followers_list,
        name="followers_list",
    ),
    path(
        "u/<str:username>/following/",
        views.following_list,
        name="following_list",
    ),
]
