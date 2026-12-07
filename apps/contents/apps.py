from django.apps import AppConfig


class ContentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.contents"
    verbose_name = "Content Library"

    def ready(self):
        from . import signals  # noqa: F401
