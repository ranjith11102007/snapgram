from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("accounts/register/", views.register, name="register"),
    path("accounts/login/", views.SnapgramLoginView.as_view(), name="login"),
    path("accounts/logout/", views.SnapgramLogoutView.as_view(), name="logout"),
    path(
        "accounts/password-reset/",
        views.SnapgramPasswordResetView.as_view(),
        name="password_reset",
    ),
    path(
        "accounts/password-reset/done/",
        views.SnapgramPasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "accounts/password-reset/<uidb64>/<token>/",
        views.SnapgramPasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "accounts/password-reset/complete/",
        views.SnapgramPasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    path(
        "accounts/password/",
        views.SnapgramPasswordChangeView.as_view(),
        name="password_change",
    ),
    path("profile/", views.own_profile, name="own_profile"),
    path("profile/edit/", views.profile_edit, name="profile_edit"),
    path("settings/", views.settings, name="settings"),
    path("saved/", views.saved_posts, name="saved_posts"),
    path("u/<str:username>/", views.profile_detail, name="profile_detail"),
]
