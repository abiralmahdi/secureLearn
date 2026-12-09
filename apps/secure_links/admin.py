from django.contrib import admin

from .models import MaskedLink, MaskedLinkAccess


class MaskedLinkAccessInline(admin.TabularInline):
    model = MaskedLinkAccess
    extra = 0
    fields = ("user", "granted_by", "granted_at", "used_at", "open_count", "last_opened_at")
    readonly_fields = ("granted_at", "used_at", "open_count", "last_opened_at")


@admin.register(MaskedLink)
class MaskedLinkAdmin(admin.ModelAdmin):
    list_display = ("title", "created_by", "expires_at", "single_use", "is_active", "created_at")
    list_filter = ("is_active", "single_use", "expires_at")
    search_fields = ("title", "notes")
    readonly_fields = ("token", "created_at", "revoked_at", "revoked_by")
    inlines = [MaskedLinkAccessInline]
    fieldsets = (
        (None, {"fields": ("title", "destination_url", "notes")}),
        ("Access", {"fields": ("token", "expires_at", "single_use", "is_active")}),
        ("Audit", {"fields": ("created_by", "created_at", "revoked_at", "revoked_by")}),
    )


@admin.register(MaskedLinkAccess)
class MaskedLinkAccessAdmin(admin.ModelAdmin):
    list_display = ("link", "user", "granted_by", "granted_at", "used_at", "open_count", "last_opened_at")
    list_filter = ("used_at",)
    search_fields = (
        "link__title",
        "user__full_name",
        "user__username",
        "user__email",
    )
    autocomplete_fields = ("link", "user", "granted_by")
