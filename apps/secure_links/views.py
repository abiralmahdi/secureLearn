from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import User
from apps.accounts.permissions import admin_required, student_required

from .forms import MaskedLinkForm
from .models import MaskedLink, MaskedLinkAccess
from .services import (
    add_users_to_link,
    consume_masked_link,
    create_masked_link,
    reactivate_masked_link,
    revoke_masked_link,
)


def _masked_url(request, link: MaskedLink) -> str:
    return request.build_absolute_uri(
        reverse("secure_links_public:resolve", kwargs={"token": link.token})
    )


def _link_queryset():
    return MaskedLink.objects.select_related("created_by").annotate(
        access_count=Count("accesses", distinct=True),
        used_count=Count(
            "accesses",
            filter=Q(accesses__used_at__isnull=False),
            distinct=True,
        ),
    )


@admin_required
def link_list(request):
    q = (request.GET.get("q") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()

    links = _link_queryset()
    if q:
        links = links.filter(
            Q(title__icontains=q)
            | Q(notes__icontains=q)
            | Q(accesses__user__full_name__icontains=q)
            | Q(accesses__user__username__icontains=q)
            | Q(accesses__user__email__icontains=q)
        ).distinct()
    if status_filter == "active":
        links = links.filter(is_active=True, expires_at__gt=timezone.now())
    elif status_filter == "expired":
        links = links.filter(is_active=True, expires_at__lte=timezone.now())
    elif status_filter == "revoked":
        links = links.filter(is_active=False)

    paginator = Paginator(links.order_by("-created_at"), 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)

    return render(
        request,
        "dashboard/secure_links/list.html",
        {
            "page_obj": page_obj,
            "q": q,
            "status_filter": status_filter,
            "querystring": params.urlencode(),
            "total_links": MaskedLink.objects.count(),
        },
    )


@admin_required
def link_create(request):
    form = MaskedLinkForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        link, granted = create_masked_link(
            title=form.cleaned_data["title"],
            destination_url=form.cleaned_data["destination_url"],
            expires_at=form.cleaned_data["expires_at"],
            users=form.cleaned_data["users"],
            actor=request.user,
            notes=form.cleaned_data.get("notes", ""),
            single_use=form.cleaned_data.get("single_use", True),
        )
        masked_url = _masked_url(request, link)
        messages.success(
            request,
            f"Secure link “{link.title}” created for {granted} user"
            f"{'s' if granted != 1 else ''}. Share this masked URL: {masked_url}",
        )
        return redirect("secure_links_admin:detail", pk=link.pk)

    return render(
        request,
        "dashboard/secure_links/form.html",
        {"form": form, "page_title": "New secure link"},
    )


@admin_required
def link_detail(request, pk):
    link = get_object_or_404(
        MaskedLink.objects.select_related("created_by", "revoked_by"), pk=pk
    )
    accesses = list(
        link.accesses.select_related("user", "granted_by").order_by(
            "used_at", "user__full_name", "user__username"
        )
    )
    granted_ids = [access.user_id for access in accesses]
    available_users = (
        User.objects.filter(role=User.Role.STUDENT, is_active=True)
        .exclude(pk__in=granted_ids)
        .order_by("full_name", "username")
    )

    return render(
        request,
        "dashboard/secure_links/detail.html",
        {
            "link": link,
            "accesses": accesses,
            "available_users": available_users,
            "masked_url": _masked_url(request, link),
            "used_count": sum(1 for access in accesses if access.used_at),
            "total_opens": sum(access.open_count for access in accesses),
        },
    )


@admin_required
@require_POST
def link_revoke(request, pk):
    link = get_object_or_404(MaskedLink, pk=pk)
    if revoke_masked_link(link, request.user):
        messages.success(request, f"“{link.title}” has been revoked.")
    else:
        messages.info(request, "This link was already inactive or revoked.")
    return redirect("secure_links_admin:detail", pk=link.pk)


@admin_required
@require_POST
def link_reactivate(request, pk):
    link = get_object_or_404(MaskedLink, pk=pk)
    if reactivate_masked_link(link, request.user):
        messages.success(request, f"“{link.title}” is active again.")
    elif link.is_expired:
        messages.error(
            request,
            "This link has expired. Create a new link with a future expiry instead.",
        )
    else:
        messages.info(request, "This link is already active.")
    return redirect("secure_links_admin:detail", pk=link.pk)


@admin_required
@require_POST
def link_add_users(request, pk):
    link = get_object_or_404(MaskedLink, pk=pk)
    user_ids = request.POST.getlist("user_ids")
    if not user_ids:
        messages.error(request, "Select at least one user to add.")
        return redirect("secure_links_admin:detail", pk=link.pk)

    users = User.objects.filter(
        pk__in=user_ids, role=User.Role.STUDENT, is_active=True
    )
    added = add_users_to_link(link, users, request.user)
    if added:
        messages.success(
            request,
            f"Added {added} user{'s' if added != 1 else ''} to “{link.title}”.",
        )
    else:
        messages.info(request, "The selected users already have this link.")
    return redirect("secure_links_admin:detail", pk=link.pk)


@student_required
def student_link_list(request):
    accesses = (
        MaskedLinkAccess.objects.filter(user=request.user)
        .select_related("link", "granted_by")
        .order_by("-link__created_at")
    )
    available = [access for access in accesses if access.status == "available"]
    return render(
        request,
        "secure_links/list.html",
        {
            "accesses": accesses,
            "available_count": len(available),
        },
    )


@login_required
def resolve(request, token):
    link = get_object_or_404(MaskedLink, token=token)

    granted = MaskedLinkAccess.objects.filter(link=link, user=request.user).exists()

    # Administrators often paste their own masked link to test it. Let them
    # preview the destination without creating or consuming a recipient grant.
    if not granted and getattr(request.user, "is_platform_admin", False):
        if not link.is_active:
            return _unavailable(request, link, "revoked")
        if link.is_expired:
            return _unavailable(request, link, "expired")
        return redirect(link.destination_url)

    # Do not confirm the link's existence to anyone who was not granted it.
    if not granted:
        raise Http404

    destination, reason = consume_masked_link(
        link.pk, request.user, request=request
    )
    if reason == "ok":
        return redirect(destination)

    return _unavailable(request, link, reason)


def _unavailable(request, link, reason):
    return render(
        request,
        "secure_links/unavailable.html",
        {"link": link, "reason": reason},
        status=410,
    )
