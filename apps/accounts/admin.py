from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class PlatformUserAdmin(UserAdmin):
    list_display = ("username", "full_name", "email", "role", "is_active", "date_joined")
    list_filter = ("role", "is_active", "is_staff", "is_superuser")
    search_fields = ("username", "full_name", "email", "contact_number")
    ordering = ("-date_joined",)
    fieldsets = UserAdmin.fieldsets + (
        (
            "Platform profile",
            {"fields": ("full_name", "contact_number", "role")},
        ),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        (
            "Platform profile",
            {"fields": ("full_name", "email", "contact_number", "role")},
        ),
    )
