from django.contrib import admin

from .models import ActivityLog


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "user", "activity_type", "content_title", "ip_address")
    list_filter = ("activity_type", "timestamp")
    search_fields = ("user__username", "user__email", "content_title")
    date_hierarchy = "timestamp"
    readonly_fields = (
        "user",
        "content",
        "content_title",
        "activity_type",
        "timestamp",
        "metadata",
        "ip_address",
    )
    ordering = ("-timestamp",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
