from django.contrib import admin

from .models import ContentShare


@admin.register(ContentShare)
class ContentShareAdmin(admin.ModelAdmin):
    list_display = ("content", "student", "is_active", "shared_by", "shared_at", "revoked_at")
    list_filter = ("is_active", "shared_at")
    search_fields = (
        "content__title",
        "student__username",
        "student__full_name",
        "student__email",
    )
    readonly_fields = ("shared_at", "revoked_at")
    autocomplete_fields = ("content", "student", "shared_by", "revoked_by")
