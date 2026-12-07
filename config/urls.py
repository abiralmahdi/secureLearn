from django.contrib import admin
from django.urls import include, path

from apps.accounts import views as account_views

urlpatterns = [
    # Django's built-in admin is kept for superuser account management and as
    # a break-glass interface. Day-to-day work happens in the custom dashboard.
    path("django-admin/", admin.site.urls),
    # Public / authentication routes (login, registration, password reset).
    path("", include("apps.accounts.urls")),
    # Landing / role-based redirect.
    path("", account_views.home, name="home"),
    # Administrator dashboard.
    path("dashboard/", account_views.admin_dashboard, name="admin_dashboard"),
    path("dashboard/topics/", include("apps.topics.urls")),
    path("dashboard/content/", include("apps.contents.urls_admin")),
    path("dashboard/sharing/", include("apps.sharing.urls")),
    path("dashboard/students/", include("apps.accounts.urls_admin")),
    path("dashboard/activity/", include("apps.activity_logs.urls")),
    # Student area.
    path("student/", include("apps.contents.urls_student")),
    # Authenticated media viewing and delivery endpoints.
    path("", include("apps.streaming.urls")),
]
