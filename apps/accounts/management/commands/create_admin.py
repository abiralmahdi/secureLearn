"""Create or update an administrator account without public registration.

Examples:
    python manage.py create_admin --username admin --email admin@example.com \
        --full-name "Site Admin"

If --password is omitted, the command prompts securely or reads
DJANGO_ADMIN_PASSWORD from the environment (useful for automated setup).
"""
from __future__ import annotations

import getpass
import os

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User


class Command(BaseCommand):
    help = "Create or promote a platform administrator account."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--email", required=True)
        parser.add_argument("--full-name", default="")
        parser.add_argument("--password", default="")
        parser.add_argument(
            "--django-admin",
            action="store_true",
            help="Also grant Django admin (is_staff + is_superuser) access.",
        )

    def handle(self, *args, **options):
        username = options["username"].strip()
        email = options["email"].strip().lower()
        full_name = options["full_name"].strip() or username
        password = options["password"] or os.getenv("DJANGO_ADMIN_PASSWORD", "")

        if not username or not email:
            raise CommandError("Username and email are required.")

        if not password:
            if not os.isatty(0):
                raise CommandError(
                    "No password supplied. Use --password or DJANGO_ADMIN_PASSWORD."
                )
            password = getpass.getpass("Password: ")
            confirm = getpass.getpass("Confirm password: ")
            if password != confirm:
                raise CommandError("Passwords do not match.")
        if len(password) < 10:
            raise CommandError("Use a password of at least 10 characters.")

        user = User.objects.filter(username__iexact=username).first()
        if user is None:
            user = User(username=username)
        elif user.role != User.Role.ADMIN and not user.is_superuser:
            self.stdout.write(
                self.style.WARNING(
                    f"Promoting existing account '{user.username}' to administrator."
                )
            )

        user.username = username
        user.email = email
        user.full_name = full_name
        user.role = User.Role.ADMIN
        user.is_active = True
        user.is_staff = True
        if options["django_admin"]:
            user.is_superuser = True
        user.set_password(password)
        user.save()

        self.stdout.write(
            self.style.SUCCESS(
                f"Administrator '{user.username}' is ready "
                f"({'superuser' if user.is_superuser else 'platform admin'})."
            )
        )
