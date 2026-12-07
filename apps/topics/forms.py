from django import forms

from apps.accounts.forms import CONTACT_RE  # re-used only for style consistency
from apps.common.utils import BootstrapFormMixin

from .models import Topic

_ = CONTACT_RE


class TopicForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Topic
        fields = ("name", "description", "thumbnail", "status")
        widgets = {
            "description": forms.Textarea(
                attrs={"rows": 3, "placeholder": "A short summary of this subject area."}
            )
        }
        help_texts = {
            "thumbnail": "Optional. JPG, PNG or WebP, up to 5 MB.",
        }

    def clean_thumbnail(self):
        image = self.cleaned_data.get("thumbnail")
        if image and getattr(image, "size", 0) > 5 * 1024 * 1024:
            raise forms.ValidationError("Thumbnail must be 5 MB or smaller.")
        return image

    def clean_name(self):
        value = self.cleaned_data["name"].strip()
        if len(value) < 2:
            raise forms.ValidationError("Topic name is too short.")
        qs = Topic.objects.filter(name__iexact=value)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A topic with this name already exists.")
        return value
