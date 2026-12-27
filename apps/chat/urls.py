from django.urls import path

from . import views

app_name = "chat"

urlpatterns = [
    path("", views.chat_inbox, name="inbox"),
    path("drawer/", views.chat_drawer, name="drawer"),
    path("start/", views.chat_start, name="start"),
    path("<int:pk>/", views.chat_thread, name="thread"),
    path("<int:pk>/panel/", views.chat_thread_panel, name="thread_panel"),
    path("<int:pk>/send/", views.chat_send, name="send"),
    path("<int:pk>/poll/", views.chat_poll, name="poll"),
    path("share/", views.chat_share, name="share"),
]
