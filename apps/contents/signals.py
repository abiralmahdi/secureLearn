from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Content, ContentFile


@receiver(post_delete, sender=ContentFile)
def delete_content_file_artifacts(sender, instance, **kwargs):
    from apps.contents.services import _delete_hls_artifacts

    if instance.file:
        try:
            instance.file.delete(save=False)
        except OSError:
            pass
    _delete_hls_artifacts(instance)


@receiver(post_delete, sender=Content)
def delete_content_thumbnail(sender, instance, **kwargs):
    if instance.thumbnail:
        try:
            instance.thumbnail.delete(save=False)
        except OSError:
            pass
