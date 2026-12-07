from __future__ import annotations

from django.contrib import messages
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.models import User
from apps.accounts.permissions import admin_required
from apps.contents.models import Content

from .models import ContentShare
from .services import revoke_shares, share_content


@admin_required
@require_GET
def student_search(request):
    """Type-ahead search used by the Share Content modal."""
    query = (request.GET.get("q") or "").strip()
    content_id = (request.GET.get("content") or "").strip()

    if len(query) < 1:
        return JsonResponse({"results": [], "query": query})

    students = User.objects.filter(role=User.Role.STUDENT, is_active=True).filter(
        Q(full_name__icontains=query)
        | Q(username__icontains=query)
        | Q(email__icontains=query)
        | Q(contact_number__icontains=query)
    )

    shared_ids = set()
    if content_id.isdigit():
        shared_ids = set(
            ContentShare.objects.filter(
                content_id=int(content_id), is_active=True
            ).values_list("student_id", flat=True)
        )

    results = [
        {
            "id": student.pk,
            "full_name": student.full_name,
            "username": student.username,
            "email": student.email,
            "contact_number": student.contact_number,
            "already_shared": student.pk in shared_ids,
        }
        for student in students.order_by("full_name", "username")[:25]
    ]
    return JsonResponse({"results": results, "query": query})


@admin_required
@require_POST
def share(request, content_id):
    content = get_object_or_404(Content, pk=content_id)
    student_ids = request.POST.getlist("student_ids")

    if not student_ids:
        messages.error(request, "Select at least one student to share with.")
        return redirect("contents_admin:detail", pk=content.pk)

    students = list(
        User.objects.filter(
            pk__in=student_ids, role=User.Role.STUDENT, is_active=True
        )
    )
    if not students:
        messages.error(request, "No valid, active students were selected.")
        return redirect("contents_admin:detail", pk=content.pk)

    granted, already = share_content(content, students, request.user)
    if granted:
        messages.success(
            request,
            f"Shared “{content.title}” with {granted} student"
            f"{'s' if granted != 1 else ''}."
            + (f" {already} already had access." if already else ""),
        )
    else:
        messages.info(request, "The selected students already have access to this content.")
    return redirect("contents_admin:detail", pk=content.pk)


@admin_required
@require_POST
def revoke(request, content_id):
    content = get_object_or_404(Content, pk=content_id)
    student_ids = request.POST.getlist("student_ids")
    if not student_ids:
        messages.error(request, "Select at least one student to revoke access from.")
        return redirect("contents_admin:detail", pk=content.pk)

    revoked = revoke_shares(content, student_ids, request.user)
    if revoked:
        messages.success(
            request,
            f"Revoked access for {revoked} student{'s' if revoked != 1 else ''}. "
            "Their live playback sessions were closed.",
        )
    else:
        messages.info(request, "No active shares matched that selection.")
    return redirect("contents_admin:detail", pk=content.pk)
