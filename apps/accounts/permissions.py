"""Role helpers and view decorators."""
from __future__ import annotations

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from .models import User


def is_admin(user) -> bool:
    return bool(
        user
        and getattr(user, "is_authenticated", False)
        and getattr(user, "is_active", False)
        and (user.is_superuser or getattr(user, "role", None) == User.Role.ADMIN)
    )


def is_student(user) -> bool:
    return bool(
        user
        and getattr(user, "is_authenticated", False)
        and getattr(user, "is_active", False)
        and getattr(user, "role", None) == User.Role.STUDENT
    )


def admin_required(view_func):
    """Allow active administrators; redirect anonymous visitors to login."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not is_admin(request.user):
            raise PermissionDenied("Administrator access is required.")
        return view_func(request, *args, **kwargs)

    return wrapper


def student_required(view_func):
    """Allow active students only. Administrators are sent to their dashboard."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if is_admin(request.user):
            from django.shortcuts import redirect

            return redirect("admin_dashboard")
        if not is_student(request.user):
            raise PermissionDenied("Student access is required.")
        return view_func(request, *args, **kwargs)

    return wrapper
