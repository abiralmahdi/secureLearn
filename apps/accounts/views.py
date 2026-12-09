from __future__ import annotations

import math

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordChangeView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.activity_logs.models import ActivityLog
from apps.activity_logs.services import log_activity
from apps.contents.models import Content, ContentFile
from apps.sharing.models import ContentShare
from apps.topics.models import Topic

from .forms import (
    AdminUserEditForm,
    StyledPasswordChangeForm,
    StyledPasswordResetForm,
    StudentLoginForm,
    StudentProfileForm,
    StudentRegistrationForm,
)
from .models import User
from .permissions import admin_required, is_admin, student_required
from .ratelimit import (
    clear_identifier_failures,
    is_rate_limited,
    lockout_remaining,
    login_limit_settings,
    record_attempt,
    register_failure,
)


def home(request):
    if not request.user.is_authenticated:
        return redirect("accounts:login")
    if is_admin(request.user):
        return redirect("admin_dashboard")
    return redirect("student:dashboard")


class StudentLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = StudentLoginForm
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        identifier = (request.POST.get("username") or "").strip()
        remaining = lockout_remaining("login", request, identifier)
        if remaining:
            form = self.get_form()
            form.add_error(
                None,
                f"Too many failed attempts. Please try again in about "
                f"{max(1, math.ceil(remaining / 60))} minute(s).",
            )
            return self.render_to_response(self.get_context_data(form=form), status=429)

        response = super().post(request, *args, **kwargs)

        if response.status_code in (301, 302):
            clear_identifier_failures("login", request, identifier)
        else:
            limits = login_limit_settings()
            register_failure("login", request, identifier, **limits)
        return response

    def get_success_url(self):
        if is_admin(self.request.user):
            return reverse("admin_dashboard")
        next_url = self.get_redirect_url()
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={self.request.get_host()},
            require_https=self.request.is_secure(),
        ):
            return next_url
        return reverse("student:dashboard")


class StudentLogoutView(LogoutView):
    next_page = reverse_lazy("accounts:login")
    http_method_names = ["post", "options"]


def register(request):
    if request.user.is_authenticated:
        return redirect("home")

    if request.method == "POST":
        from django.conf import settings

        register_limit = settings.REGISTER_RATE_LIMIT_ATTEMPTS
        register_window = settings.REGISTER_RATE_LIMIT_WINDOW_SECONDS
        if is_rate_limited(
            "register", request, None, limit=register_limit, window=register_window
        ):
            messages.error(request, "Too many registration attempts. Please try again later.")
            return render(
                request,
                "accounts/register.html",
                {"form": StudentRegistrationForm()},
                status=429,
            )
        record_attempt("register", request, None, window=register_window)
        form = StudentRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(
                request,
                user,
                backend="apps.accounts.backends.EmailOrUsernameBackend",
            )
            log_activity(
                user,
                ActivityLog.Type.REGISTER,
                request=request,
                metadata={"username": user.username},
            )
            messages.success(
                request,
                "Welcome aboard! Your account is ready.",
            )
            return redirect("student:dashboard")
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = StudentRegistrationForm()

    return render(request, "accounts/register.html", {"form": form})


@student_required
def profile(request):
    if request.method == "POST":
        form = StudentProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            log_activity(
                request.user,
                ActivityLog.Type.PROFILE_UPDATE,
                request=request,
            )
            messages.success(request, "Your profile has been updated.")
            return redirect("accounts:profile")
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = StudentProfileForm(instance=request.user)
    return render(request, "accounts/profile.html", {"form": form})


class StudentPasswordChangeView(PasswordChangeView):
    template_name = "accounts/password_change.html"
    form_class = StyledPasswordChangeForm
    success_url = reverse_lazy("accounts:profile")

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:login")
        if is_admin(request.user):
            return redirect("admin_dashboard")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        log_activity(
            self.request.user,
            ActivityLog.Type.PASSWORD_CHANGE,
            request=self.request,
        )
        messages.success(self.request, "Your password has been changed.")
        return response


class ThrottledPasswordResetView(PasswordResetView):
    """Slow down reset-email abuse without leaking whether an email exists."""

    template_name = "accounts/password_reset_form.html"
    form_class = StyledPasswordResetForm
    email_template_name = "accounts/password_reset_email.txt"
    subject_template_name = "accounts/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")

    def post(self, request, *args, **kwargs):
        email = (request.POST.get("email") or "").strip().lower()
        if is_rate_limited("reset", request, email, limit=5, window=900):
            messages.error(
                request,
                "Too many password reset requests. Please wait a few minutes and try again.",
            )
            return self.render_to_response(
                self.get_context_data(form=self.get_form()), status=429
            )
        record_attempt("reset", request, email, window=900)
        return super().post(request, *args, **kwargs)


class StyledPasswordResetDoneView(PasswordResetDoneView):
    template_name = "accounts/password_reset_done.html"


@admin_required
def admin_dashboard(request):
    total_students = User.objects.filter(role=User.Role.STUDENT).count()
    active_students = User.objects.filter(role=User.Role.STUDENT, is_active=True).count()
    total_topics = Topic.objects.count()
    total_content = Content.objects.count()
    published_content = Content.objects.filter(status=Content.Status.PUBLISHED).count()
    total_videos = ContentFile.objects.filter(file_type=ContentFile.FileType.VIDEO).count()
    total_pdfs = ContentFile.objects.filter(file_type=ContentFile.FileType.PDF).count()
    total_shares = ContentShare.objects.filter(is_active=True).count()

    stats = {
        "total_students": total_students,
        "active_students": active_students,
        "total_topics": total_topics,
        "total_content": total_content,
        "published_content": published_content,
        "total_videos": total_videos,
        "total_pdfs": total_pdfs,
        "total_shares": total_shares,
    }

    recent_shares = (
        ContentShare.objects.filter(is_active=True)
        .select_related("student", "content", "content__topic", "shared_by")
        .order_by("-shared_at")[:8]
    )
    recent_activity = (
        ActivityLog.objects.select_related("user", "content")
        .order_by("-timestamp")[:10]
    )
    pending_videos = ContentFile.objects.filter(
        file_type=ContentFile.FileType.VIDEO
    ).exclude(hls_status=ContentFile.HlsStatus.READY).count()

    return render(
        request,
        "dashboard/overview.html",
        {
            "stats": stats,
            "recent_shares": recent_shares,
            "recent_activity": recent_activity,
            "pending_videos": pending_videos,
        },
    )


@admin_required
def student_list(request):
    q = (request.GET.get("q") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()

    students = User.objects.filter(role=User.Role.STUDENT).annotate(
        active_share_count=Count(
            "content_shares", filter=Q(content_shares__is_active=True), distinct=True
        )
    )
    if q:
        students = students.filter(
            Q(full_name__icontains=q)
            | Q(username__icontains=q)
            | Q(email__icontains=q)
            | Q(contact_number__icontains=q)
        )
    if status_filter == "active":
        students = students.filter(is_active=True)
    elif status_filter == "inactive":
        students = students.filter(is_active=False)

    paginator = Paginator(students.order_by("-date_joined"), 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    params = request.GET.copy()
    params.pop("page", None)

    return render(
        request,
        "dashboard/students/list.html",
        {
            "page_obj": page_obj,
            "q": q,
            "status_filter": status_filter,
            "querystring": params.urlencode(),
            "total_students": User.objects.filter(role=User.Role.STUDENT).count(),
        },
    )


@admin_required
def student_detail(request, pk):
    student = get_object_or_404(User, pk=pk, role=User.Role.STUDENT)
    shares = (
        student.content_shares.select_related(
            "content", "content__topic", "shared_by"
        ).order_by("-is_active", "-shared_at")
    )
    recent_activity = (
        ActivityLog.objects.filter(user=student)
        .select_related("content")
        .order_by("-timestamp")[:12]
    )
    return render(
        request,
        "dashboard/students/detail.html",
        {
            "student": student,
            "shares": shares,
            "recent_activity": recent_activity,
            "active_shares_count": shares.filter(is_active=True).count(),
            "revealed_password": student.get_revealed_password(),
        },
    )


@admin_required
def student_edit(request, pk):
    student = get_object_or_404(User, pk=pk, role=User.Role.STUDENT)

    if request.method == "POST":
        form = AdminUserEditForm(request.POST, instance=student)
        if form.is_valid():
            password_changed = bool(form.cleaned_data.get("new_password1"))
            form.save()
            log_activity(
                request.user,
                ActivityLog.Type.ADMIN_PASSWORD_RESET
                if password_changed
                else ActivityLog.Type.ADMIN_USER_UPDATE,
                request=request,
                metadata={
                    "student_id": student.pk,
                    "student_username": student.username,
                },
            )
            messages.success(
                request,
                f"{student.display_name} has been updated"
                + (" and their password was reset." if password_changed else "."),
            )
            return redirect("accounts_admin:student_detail", pk=student.pk)
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = AdminUserEditForm(instance=student)

    return render(
        request,
        "dashboard/students/edit.html",
        {"form": form, "student": student},
    )


@admin_required
@require_POST
def student_toggle_active(request, pk):
    student = get_object_or_404(User, pk=pk, role=User.Role.STUDENT)
    activate = not student.is_active

    from .services import set_student_active

    set_student_active(student, activate, actor=request.user)
    messages.success(
        request,
        f"{student.display_name} has been {'activated' if activate else 'deactivated'}.",
    )
    next_url = request.POST.get("next") or ""
    if next_url.startswith("/dashboard/users/"):
        return HttpResponseRedirect(next_url)
    return redirect("accounts_admin:student_detail", pk=student.pk)
