from django.urls import path
from django.contrib.auth.views import (
    PasswordResetCompleteView,
    PasswordResetConfirmView,
)

from . import views
from .forms import StyledSetPasswordForm

app_name = "accounts"

urlpatterns = [
    path("login/", views.StudentLoginView.as_view(), name="login"),
    path("register/", views.register, name="register"),
    path("logout/", views.StudentLogoutView.as_view(), name="logout"),
    path("profile/", views.profile, name="profile"),
    path("password/change/", views.StudentPasswordChangeView.as_view(), name="password_change"),
    path(
        "password-reset/",
        views.ThrottledPasswordResetView.as_view(),
        name="password_reset",
    ),
    path(
        "password-reset/sent/",
        views.StyledPasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "password-reset/<uidb64>/<token>/",
        PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
            form_class=StyledSetPasswordForm,
            success_url="/password-reset/complete/",
        ),
        name="password_reset_confirm",
    ),
    path(
        "password-reset/complete/",
        PasswordResetCompleteView.as_view(
            template_name="accounts/password_reset_complete.html"
        ),
        name="password_reset_complete",
    ),
]
