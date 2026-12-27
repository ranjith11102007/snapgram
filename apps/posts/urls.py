from django.urls import path

from . import views

app_name = "posts"

urlpatterns = [
    path("new/", views.post_create, name="create"),
    path("<int:pk>/", views.post_detail, name="detail"),
    path("<int:pk>/edit/", views.post_edit, name="edit"),
    path("<int:pk>/delete/", views.post_delete, name="delete"),
    path("<int:pk>/like/", views.toggle_like, name="toggle_like"),
    path("<int:pk>/save/", views.toggle_save, name="toggle_save"),
    path("<int:pk>/comment/", views.add_comment, name="add_comment"),
    path("<int:pk>/comment/<int:comment_id>/edit/", views.comment_edit, name="comment_edit"),
    path("<int:pk>/comment/<int:comment_id>/delete/", views.comment_delete, name="comment_delete"),
]
