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
    path("dashboard/users/", include("apps.accounts.urls_admin")),
    path("dashboard/links/", include("apps.secure_links.urls_admin")),
    path("dashboard/activity/", include("apps.activity_logs.urls")),
    # User library (role identifiers stay stable internally).
    path("library/", include("apps.contents.urls_student")),
    path("library/links/", include("apps.secure_links.urls_student")),
    # Masked one-time links resolve from a short root URL.
    path("", include("apps.secure_links.urls_public")),
    # Authenticated media viewing and delivery endpoints.
    path("", include("apps.streaming.urls")),
]
