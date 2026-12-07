from django.contrib import admin

from .models import Content, ContentFile


class ContentFileInline(admin.TabularInline):
    model = ContentFile
    extra = 0
    fields = ("original_filename", "file_type", "file", "display_order", "hls_status")
    readonly_fields = ("hls_status",)


@admin.register(Content)
class ContentAdmin(admin.ModelAdmin):
    list_display = ("title", "topic", "status", "created_by", "created_at", "updated_at")
    list_filter = ("status", "topic")
    search_fields = ("title", "description", "topic__name")
    readonly_fields = ("created_at", "updated_at")
    inlines = [ContentFileInline]


@admin.register(ContentFile)
class ContentFileAdmin(admin.ModelAdmin):
    list_display = (
        "original_filename",
        "content",
        "file_type",
        "hls_status",
        "size_bytes",
        "uploaded_at",
    )
    list_filter = ("file_type", "hls_status")
    search_fields = ("original_filename", "content__title")
    readonly_fields = ("uuid", "size_bytes", "uploaded_at", "hls_status", "hls_error")
