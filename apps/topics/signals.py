from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Topic


@receiver(post_delete, sender=Topic)
def delete_topic_thumbnail(sender, instance, **kwargs):
    if instance.thumbnail:
        instance.thumbnail.delete(save=False)
