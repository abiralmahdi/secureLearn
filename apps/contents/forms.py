from __future__ import annotations

from django import forms
from django.core.exceptions import ValidationError

from apps.common.utils import BootstrapFormMixin

from .models import Content, ContentFile
from .validators import validate_thumbnail, validate_uploaded_file


class ContentForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Content
        fields = ("title", "topic", "description", "thumbnail", "status")
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Introduction to Network Security"}),
            "description": forms.Textarea(
                attrs={"rows": 4, "placeholder": "What will students learn from this material?"}
            ),
        }
        help_texts = {
            "thumbnail": "Optional. JPG, PNG or WebP, up to 5 MB.",
            "status": "Draft and archived content is never visible to students.",
        }

    def clean_title(self):
        title = self.cleaned_data["title"].strip()
        if len(title) < 3:
            raise ValidationError("Title is too short.")
        return title

    def clean_thumbnail(self):
        image = self.cleaned_data.get("thumbnail")
        validate_thumbnail(image)
        return image


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"multiple": True}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_clean = super().clean
        if isinstance(data, (list, tuple)):
            return [single_clean(item, initial) for item in data]
        return [single_clean(data, initial)]


class ContentFileUploadForm(BootstrapFormMixin, forms.Form):
    files = MultipleFileField(
        label="Add files",
        help_text="Select one or more videos and/or PDF files.",
        widget=MultipleFileInput(
            attrs={
                "multiple": True,
                "accept": ".mp4,.m4v,.mov,.webm,.mkv,.pdf,application/pdf,video/*",
            }
        ),
    )

    def clean_files(self):
        files = self.cleaned_data.get("files") or []
        if not files:
            raise ValidationError("Choose at least one file.")
        for upload in files:
            validate_uploaded_file(upload)
        return files


class ContentFileReplaceForm(BootstrapFormMixin, forms.Form):
    file = forms.FileField(
        label="Replacement file",
        widget=forms.ClearableFileInput(
            attrs={
                "accept": ".mp4,.m4v,.mov,.webm,.mkv,.pdf,application/pdf,video/*"
            }
        ),
    )

    def __init__(self, *args, expected_type: str | None = None, **kwargs):
        self.expected_type = expected_type
        super().__init__(*args, **kwargs)

    def clean_file(self):
        upload = self.cleaned_data["file"]
        info = validate_uploaded_file(upload)
        if self.expected_type and info.file_type != self.expected_type:
            expected_label = (
                "video" if self.expected_type == ContentFile.FileType.VIDEO else "PDF"
            )
            raise ValidationError(f"Choose a replacement {expected_label} file.")
        return upload
