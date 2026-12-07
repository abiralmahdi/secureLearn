from django.apps import AppConfig


class TopicsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.topics"
    verbose_name = "Topics & Subjects"

    def ready(self):
        from . import signals  # noqa: F401
