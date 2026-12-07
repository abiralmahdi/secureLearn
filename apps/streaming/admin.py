from django.contrib import admin

from .models import PlaybackSession


@admin.register(PlaybackSession)
class PlaybackSessionAdmin(admin.ModelAdmin):
    list_display = ("user", "content_file", "created_at", "expires_at", "revoked_at", "revoked_reason")
    list_filter = ("revoked_reason", "created_at")
    search_fields = ("user__username", "content_file__original_filename")
    readonly_fields = (
        "id",
        "user",
        "content_file",
        "share",
        "created_at",
        "last_seen",
        "expires_at",
        "revoked_at",
        "revoked_reason",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
