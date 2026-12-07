"""Content file operations kept out of views so they remain testable."""
from __future__ import annotations

import shutil

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.activity_logs.models import ActivityLog
from apps.activity_logs.services import log_activity

from .models import Content, ContentFile
from .validators import validate_uploaded_file


def _hls_dir(file_obj: ContentFile):
    return settings.HLS_ROOT / str(file_obj.uuid)


def _delete_hls_artifacts(file_obj: ContentFile) -> None:
    path = _hls_dir(file_obj)
    try:
        resolved = path.resolve()
        root = settings.HLS_ROOT.resolve()
        if root in resolved.parents and resolved.exists():
            shutil.rmtree(resolved)
    except OSError:
        pass


def _enqueue(file_id: int) -> None:
    from apps.streaming.hls import enqueue_hls_build

    enqueue_hls_build(file_id)


@transaction.atomic
def add_files_to_content(content: Content, uploads, actor) -> list[ContentFile]:
    next_order = (
        content.files.aggregate(max_order=Max("display_order"))["max_order"] or 0
    ) + 1
    created: list[ContentFile] = []
    video_ids: list[int] = []

    for upload in uploads:
        info = validate_uploaded_file(upload)
        content_file = ContentFile(
            content=content,
            file_type=info.file_type,
            original_filename=info.original_filename,
            size_bytes=info.size,
            mime_type=info.mime_type,
            display_order=next_order,
            hls_status=(
                ContentFile.HlsStatus.PENDING
                if info.file_type == ContentFile.FileType.VIDEO
                else ContentFile.HlsStatus.NOT_REQUIRED
            ),
        )
        content_file.file = upload
        content_file.save()
        created.append(content_file)
        if info.file_type == ContentFile.FileType.VIDEO:
            video_ids.append(content_file.pk)
        next_order += 1

    Content.objects.filter(pk=content.pk).update(updated_at=timezone.now())

    log_activity(
        actor,
        ActivityLog.Type.FILE_UPLOAD,
        content=content,
        metadata={
            "file_ids": [str(cf.uuid) for cf in created],
            "filenames": [cf.original_filename for cf in created],
            "count": len(created),
        },
    )

    for file_id in video_ids:
        transaction.on_commit(lambda fid=file_id: _enqueue(fid))

    return created


@transaction.atomic
def replace_content_file(content_file: ContentFile, upload, actor) -> ContentFile:
    info = validate_uploaded_file(upload)
    if info.file_type != content_file.file_type:
        raise ValidationError("The replacement must be the same file type.")

    old_name = content_file.file.name
    old_storage = content_file.file.storage
    old_filename = content_file.original_filename

    content_file.file = upload
    content_file.original_filename = info.original_filename
    content_file.size_bytes = info.size
    content_file.mime_type = info.mime_type
    content_file.duration_seconds = None
    content_file.hls_error = ""
    content_file.hls_status = (
        ContentFile.HlsStatus.PENDING
        if content_file.is_video
        else ContentFile.HlsStatus.NOT_REQUIRED
    )
    content_file.save()

    if old_name:
        try:
            old_storage.delete(old_name)
        except OSError:
            pass
    if content_file.is_video:
        _delete_hls_artifacts(content_file)

    Content.objects.filter(pk=content_file.content_id).update(updated_at=timezone.now())

    log_activity(
        actor,
        ActivityLog.Type.FILE_REPLACE,
        content=content_file.content,
        metadata={
            "file_id": str(content_file.uuid),
            "old_filename": old_filename,
            "new_filename": content_file.original_filename,
        },
    )

    if content_file.is_video:
        transaction.on_commit(lambda fid=content_file.pk: _enqueue(fid))

    return content_file


@transaction.atomic
def delete_content_file(content_file: ContentFile, actor) -> None:
    content = content_file.content
    log_activity(
        actor,
        ActivityLog.Type.FILE_DELETE,
        content=content,
        metadata={
            "file_id": str(content_file.uuid),
            "filename": content_file.original_filename,
        },
    )
    content_file.delete()  # post_delete signal removes the file and HLS artifacts
    Content.objects.filter(pk=content.pk).update(updated_at=timezone.now())


@transaction.atomic
def move_content_file(content_file: ContentFile, direction: str) -> bool:
    if direction not in {"up", "down"}:
        return False
    files = list(
        ContentFile.objects.filter(content=content_file.content).order_by(
            "display_order", "id"
        )
    )
    try:
        index = next(i for i, item in enumerate(files) if item.pk == content_file.pk)
    except StopIteration:
        return False
    target = index - 1 if direction == "up" else index + 1
    if target < 0 or target >= len(files):
        return False

    files[index], files[target] = files[target], files[index]
    for position, item in enumerate(files, start=1):
        ContentFile.objects.filter(pk=item.pk).update(display_order=position)
    Content.objects.filter(pk=content_file.content_id).update(updated_at=timezone.now())
    return True


def delete_content(content: Content, actor) -> None:
    """Delete content and its files, retaining an audit record with a title snapshot."""
    content_id = content.pk
    title = content.title
    log_activity(
        actor,
        ActivityLog.Type.CONTENT_DELETE,
        content=content,
        content_title=title,
        metadata={"content_id": content_id, "title": title},
    )
    content.delete()
