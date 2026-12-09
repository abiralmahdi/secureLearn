import re

from django import forms
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from apps.common.utils import BootstrapFormMixin

from .models import User

CONTACT_RE = re.compile(r"^\+?[0-9][0-9\s\-()]{6,19}$")


class StudentRegistrationForm(BootstrapFormMixin, UserCreationForm):
    full_name = forms.CharField(
        label="Full name",
        max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "e.g. Aditi Sharma", "autocomplete": "name"}),
    )
    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(attrs={"placeholder": "you@example.com", "autocomplete": "email"}),
    )
    contact_number = forms.CharField(
        label="Contact number",
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "+91 98765 43210", "autocomplete": "tel"}),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("full_name", "username", "email", "contact_number")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].help_text = "Letters, digits and @/./+/-/_ only."
        self.fields["username"].widget.attrs.update(
            {"placeholder": "Choose a username", "autocomplete": "username"}
        )
        self.fields["password1"].widget.attrs.update({"autocomplete": "new-password"})
        self.fields["password2"].widget.attrs.update({"autocomplete": "new-password"})
        for name in ("username", "password1", "password2"):
            self.fields[name].help_text = self.fields[name].help_text or ""

    def clean_full_name(self):
        value = self.cleaned_data["full_name"].strip()
        if len(value) < 3:
            raise ValidationError("Please enter your full name (at least 3 characters).")
        return value

    def clean_username(self):
        value = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=value).exists():
            raise ValidationError("This username is already taken.")
        return value

    def clean_email(self):
        value = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise ValidationError("An account with this email address already exists.")
        return value

    def clean_contact_number(self):
        value = (self.cleaned_data.get("contact_number") or "").strip()
        if value and not CONTACT_RE.match(value):
            raise ValidationError("Enter a valid contact number (7-20 digits, optional + and spaces).")
        return value

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.STUDENT
        user.email = self.cleaned_data["email"]
        user.full_name = self.cleaned_data["full_name"]
        user.contact_number = self.cleaned_data.get("contact_number", "")
        if commit:
            user.save()
        return user


class StudentLoginForm(BootstrapFormMixin, AuthenticationForm):
    username = forms.CharField(
        label="Username or email",
        widget=forms.TextInput(
            attrs={"autofocus": True, "autocomplete": "username", "placeholder": "Username or email"}
        ),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "current-password", "placeholder": "Your password"}
        ),
    )

    error_messages = {
        "invalid_login": "The username/email or password you entered is incorrect.",
        "inactive": "This account has been deactivated. Please contact the administrator.",
    }


class StudentProfileForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ("full_name", "email", "contact_number")
        widgets = {
            "full_name": forms.TextInput(attrs={"autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "contact_number": forms.TextInput(attrs={"autocomplete": "tel"}),
        }

    def clean_email(self):
        value = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=value).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Another account already uses this email address.")
        return value

    def clean_contact_number(self):
        value = (self.cleaned_data.get("contact_number") or "").strip()
        if value and not CONTACT_RE.match(value):
            raise ValidationError("Enter a valid contact number (7-20 digits, optional + and spaces).")
        return value


class AdminUserEditForm(BootstrapFormMixin, forms.ModelForm):
    """Administrator form to edit a user's details and optionally reset the password."""

    new_password1 = forms.CharField(
        label="New password",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Leave blank to keep the current password.",
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = User
        fields = ("full_name", "username", "email", "contact_number")
        widgets = {
            "full_name": forms.TextInput(attrs={"autocomplete": "name"}),
            "username": forms.TextInput(attrs={"autocomplete": "username"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "contact_number": forms.TextInput(attrs={"autocomplete": "tel"}),
        }

    def clean_username(self):
        value = self.cleaned_data["username"].strip()
        if (
            User.objects.filter(username__iexact=value)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise ValidationError("This username is already taken.")
        return value

    def clean_email(self):
        value = self.cleaned_data["email"].strip().lower()
        if (
            User.objects.filter(email__iexact=value)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise ValidationError("Another account already uses this email address.")
        return value

    def clean_contact_number(self):
        value = (self.cleaned_data.get("contact_number") or "").strip()
        if value and not CONTACT_RE.match(value):
            raise ValidationError(
                "Enter a valid contact number (7-20 digits, optional + and spaces)."
            )
        return value

    def clean(self):
        cleaned = super().clean()
        first = cleaned.get("new_password1") or ""
        second = cleaned.get("new_password2") or ""
        if first or second:
            if first != second:
                self.add_error(
                    "new_password2", "The two password fields didn’t match."
                )
            elif first:
                try:
                    validate_password(first, self.instance)
                except ValidationError as error:
                    self.add_error("new_password1", error)
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        new_password = self.cleaned_data.get("new_password1")
        if new_password:
            user.set_password(new_password)
        if commit:
            user.save()
        return user


class StyledPasswordChangeForm(BootstrapFormMixin, PasswordChangeForm):
    pass


class StyledPasswordResetForm(BootstrapFormMixin, PasswordResetForm):
    email = forms.EmailField(
        label="Email address",
        max_length=254,
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "The email on your account"}
        ),
    )


class StyledSetPasswordForm(BootstrapFormMixin, SetPasswordForm):
    pass
