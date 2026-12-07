from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

from apps.accounts.permissions import admin_required
from apps.contents.models import Content

from .models import ActivityLog


@admin_required
def activity_list(request):
    q = (request.GET.get("q") or "").strip()
    type_filter = (request.GET.get("type") or "").strip()
    content_id = (request.GET.get("content") or "").strip()

    logs = ActivityLog.objects.select_related("user", "content")
    if q:
        logs = logs.filter(
            Q(user__full_name__icontains=q)
            | Q(user__username__icontains=q)
            | Q(user__email__icontains=q)
            | Q(content_title__icontains=q)
            | Q(metadata__icontains=q)
        )
    if type_filter and type_filter in ActivityLog.Type.values:
        logs = logs.filter(activity_type=type_filter)
    if content_id.isdigit():
        logs = logs.filter(content_id=content_id)

    paginator = Paginator(logs.order_by("-timestamp"), 50)
    page_obj = paginator.get_page(request.GET.get("page"))

    params = request.GET.copy()
    params.pop("page", None)

    return render(
        request,
        "dashboard/activity/list.html",
        {
            "page_obj": page_obj,
            "q": q,
            "type_filter": type_filter,
            "content_id": content_id,
            "activity_types": ActivityLog.Type.choices,
            "querystring": params.urlencode(),
            "content_options": Content.objects.only("id", "title").order_by("title"),
        },
    )
