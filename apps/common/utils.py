"""Small, dependency-free helpers shared across apps."""
from __future__ import annotations

import ipaddress
from typing import Iterable

from django import forms


class BootstrapFormMixin:
    """Add sensible Bootstrap 5 classes to every widget in a form."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css = "form-select"
            elif isinstance(widget, forms.FileInput):
                css = "form-control"
            else:
                css = "form-control"
            existing = widget.attrs.get("class", "")
            if css not in existing.split():
                widget.attrs["class"] = f"{existing} {css}".strip()
            if field.required and not isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("aria-required", "true")


def client_ip(request) -> str | None:
    """Return a validated REMOTE_ADDR.

    X-Forwarded-For is deliberately ignored unless the deployment explicitly
    sets TRUST_X_FORWARDED_FOR; trusting it blindly allows rate-limit evasion.
    """
    if request is None:
        return None
    raw = (request.META.get("REMOTE_ADDR") or "").strip()
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        return None


def human_filesize(num_bytes: int | None) -> str:
    if not num_bytes:
        return "0 B"
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} TB"


def truncate_filename(name: str, max_length: int = 200) -> str:
    """Keep a display-only filename safe and bounded."""
    name = (name or "file").replace("\\", "/").split("/")[-1].strip()
    name = "".join(ch for ch in name if ch.isprintable())
    if len(name) <= max_length:
        return name or "file"
    stem, dot, ext = name.rpartition(".")
    if dot and len(ext) <= 10:
        keep = max_length - len(ext) - 1
        return f"{stem[:keep]}.{ext}"
    return name[:max_length]


def chunks(items: Iterable, size: int):
    bucket = []
    for item in items:
        bucket.append(item)
        if len(bucket) == size:
            yield bucket
            bucket = []
    if bucket:
        yield bucket
