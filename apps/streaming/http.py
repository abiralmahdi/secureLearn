"""HTTP helpers for private file delivery with byte-range support."""
from __future__ import annotations

import os
import re

from django.http import FileResponse, HttpResponse

RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


class _LimitedReader:
    """Read at most ``length`` bytes from an already-positioned file.

    ``FileResponse`` recalculates Content-Length from the current position to
    EOF, which would undo a byte-range limit. This wrapper exposes only the
    requested window and intentionally has no seek/tell methods.
    """

    def __init__(self, file_obj, length: int):
        self._file = file_obj
        self._remaining = length
        self.name = getattr(file_obj, "name", "")

    def read(self, size: int = -1) -> bytes:
        if self._remaining <= 0:
            return b""
        if size is None or size < 0:
            size = self._remaining
        data = self._file.read(min(size, self._remaining))
        self._remaining -= len(data)
        return data

    def close(self) -> None:
        self._file.close()


def _file_size(file_obj) -> int | None:
    """Return the size of any file-like object, or None when unknown.

    Django's FieldFile has a ``.size`` attribute, but a plain file returned by
    ``Path.open()`` (used for HLS segments) does not. Fall back to fstat and,
    finally, a seek to the end so both kinds of handles work.
    """
    size = getattr(file_obj, "size", None)
    if isinstance(size, int):
        return size
    try:
        return os.fstat(file_obj.fileno()).st_size
    except (OSError, ValueError, AttributeError):
        pass
    try:
        current = file_obj.tell()
        file_obj.seek(0, os.SEEK_END)
        size = file_obj.tell()
        file_obj.seek(current)
        return size
    except (OSError, ValueError, AttributeError):
        return None


def private_file_response(
    request,
    file_obj,
    content_type: str,
    *,
    filename: str,
    cache_control: str = "private, no-store",
):
    """Serve an open file with a safe inline filename and optional Range.

    The caller is responsible for authorization. Only a single byte range is
    supported, which is what HTML5 media and PDF.js require.
    """
    size = _file_size(file_obj)
    if size is None:
        return HttpResponse(status=404)

    headers = {
        "Cache-Control": cache_control,
        "X-Content-Type-Options": "nosniff",
        "Accept-Ranges": "bytes",
    }

    range_header = (request.META.get("HTTP_RANGE") or "").strip()
    if range_header:
        match = RANGE_RE.match(range_header)
        if not match:
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{size}"
            return response
        start_raw, end_raw = match.groups()
        if not start_raw and not end_raw:
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{size}"
            return response
        if start_raw:
            start = int(start_raw)
            end = int(end_raw) if end_raw else size - 1
        else:
            # Suffix range: last N bytes.
            suffix = int(end_raw)
            start = max(0, size - suffix)
            end = size - 1
        if start >= size or start > end:
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{size}"
            return response
        end = min(end, size - 1)
        length = end - start + 1
        try:
            file_obj.seek(start)
        except (OSError, ValueError):
            return HttpResponse(status=404)
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        headers["Content-Length"] = str(length)
        return FileResponse(
            _LimitedReader(file_obj, length),
            status=206,
            content_type=content_type,
            headers=headers,
            filename=filename,
        )

    headers["Content-Length"] = str(size)
    return FileResponse(
        file_obj,
        content_type=content_type,
        headers=headers,
        filename=filename,
    )
