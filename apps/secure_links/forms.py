from __future__ import annotations

from datetime import timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.accounts.models import User
from apps.common.utils import BootstrapFormMixin

from .models import MaskedLink
from .validators import validate_redirect_url


class MaskedLinkForm(BootstrapFormMixin, forms.ModelForm):
    users = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(),
        label="Share with users",
        widget=forms.CheckboxSelectMultiple,
        help_text="Only the selected users can open this link, and each user can open it once.",
    )
    # Declared explicitly so a scheme-less paste ("example.com/path") reaches
    # clean_destination_url(), which normalises it to https before saving.
    destination_url = forms.CharField(
        max_length=2048,
        label="Destination URL",
        widget=forms.URLInput(
            attrs={
                "placeholder": "https://example.com/recording",
                "autocomplete": "off",
            }
        ),
        help_text="Stored server-side. Users only ever see the masked link, never this URL.",
    )

    class Meta:
        model = MaskedLink
        fields = ("title", "destination_url", "expires_at", "single_use", "notes")
        widgets = {
            "title": forms.TextInput(
                attrs={"placeholder": "e.g. Week 3 live session"}
            ),
            "expires_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "notes": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Optional note for your own records"}
            ),
        }
        labels = {
            "expires_at": "Link expires at",
            "single_use": "One-time view",
        }
        help_texts = {
            "expires_at": "Choose how long the link stays valid.",
            "single_use": (
                "Checked: each recipient can open the link once. Unchecked: "
                "recipients can open it repeatedly until it expires."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["users"].queryset = (
            User.objects.filter(role=User.Role.STUDENT, is_active=True)
            .order_by("full_name", "username")
        )
        # BootstrapFormMixin treats checkbox lists like text inputs; reset it.
        self.fields["users"].widget.attrs["class"] = "user-checkbox-list"
        self.fields["expires_at"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d %H:%M:%S",
        ]
        if not self.is_bound and not self.instance.pk:
            default_expiry = timezone.localtime(timezone.now() + timedelta(hours=24))
            self.fields["expires_at"].initial = default_expiry.strftime(
                "%Y-%m-%dT%H:%M"
            )

    def clean_destination_url(self):
        return validate_redirect_url(self.cleaned_data.get("destination_url"))

    def clean_expires_at(self):
        value = self.cleaned_data.get("expires_at")
        if value and value <= timezone.now():
            raise ValidationError("Choose an expiry date and time in the future.")
        return value
