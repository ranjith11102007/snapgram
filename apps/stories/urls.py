from django.urls import path

from . import views

app_name = "stories"

urlpatterns = [
    path("", views.story_list, name="list"),
    path("replies/", views.story_replies, name="replies"),
    path("new/", views.story_create, name="create"),
    path("<int:pk>/", views.story_view, name="view"),
    path("<int:pk>/react/", views.story_react, name="react"),
    path("<int:pk>/like/", views.story_like, name="like"),
    path("<int:pk>/reply/", views.story_reply, name="reply"),
    path("<int:pk>/delete/", views.story_delete, name="delete"),
]
