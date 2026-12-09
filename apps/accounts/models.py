from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Platform user.

    Two roles exist. Administrators are only ever created through a management
    command or Django's superuser flow; the public registration form always
    creates students.
    """

    class Role(models.TextChoices):
        ADMIN = "admin", "Administrator"
        STUDENT = "student", "User"

    email = models.EmailField("email address", unique=True)
    full_name = models.CharField(max_length=150)
    contact_number = models.CharField(max_length=20, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT)
    # Raw password text so administrators can view it. Django's hashed
    # `password` field above is still what authenticates the user. Only set for
    # passwords created or changed after this feature was enabled.
    plain_password = models.TextField(blank=True, default="", editable=False)

    REQUIRED_FIELDS = ["email", "full_name"]

    class Meta:
        ordering = ["-date_joined"]
        indexes = [
            models.Index(fields=["role", "is_active"]),
            models.Index(fields=["email"]),
        ]

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        if self.full_name:
            self.full_name = self.full_name.strip()
        if self.is_superuser:
            self.role = self.Role.ADMIN
            self.is_staff = True
        super().save(*args, **kwargs)

    def get_full_name(self) -> str:
        return self.full_name or self.username

    def get_short_name(self) -> str:
        return self.full_name.split(" ")[0] if self.full_name else self.username

    @property
    def is_student(self) -> bool:
        return self.role == self.Role.STUDENT

    @property
    def is_platform_admin(self) -> bool:
        return self.is_active and (
            self.is_superuser or self.role == self.Role.ADMIN
        )

    @property
    def display_name(self) -> str:
        return self.get_full_name()

    def set_password(self, raw_password):
        super().set_password(raw_password)
        # Store the raw text alongside the hash so the admin UI can show it.
        self.plain_password = raw_password or ""

    def set_unusable_password(self):
        super().set_unusable_password()
        self.plain_password = ""

    def get_revealed_password(self) -> str:
        """Return the stored raw password, or an empty string if unknown."""
        return self.plain_password or ""

    @property
    def has_revealed_password(self) -> bool:
        return bool(self.plain_password)

    def __str__(self) -> str:
        return f"{self.display_name} ({self.username})"
