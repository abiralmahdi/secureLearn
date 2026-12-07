"""Signed, option-bound, short-lived playback/PDF tokens.

Tokens are signed with Django's SECRET_KEY and a dedicated salt, carry the user
and file identity, and are valid only for the configured TTL. They are never a
substitute for server-side permission checks: every endpoint that accepts a
token also re-checks the active share and playback session.
"""
from __future__ import annotations

import time

from django.conf import settings
from django.core import signing

PURPOSE_STREAM = "stream"
PURPOSE_PDF = "pdf"


def ttl_for(purpose: str) -> int:
    return settings.PDF_TOKEN_TTL if purpose == PURPOSE_PDF else settings.STREAM_TOKEN_TTL


def issue_token(user, content_file, purpose: str, *, session_id=None) -> str:
    payload = {
        "v": 1,
        "p": purpose,
        "u": user.pk,
        "f": str(content_file.uuid),
        "c": content_file.content_id,
        "iat": int(time.time()),
        "sid": str(session_id) if session_id else "",
    }
    return signing.dumps(payload, salt=settings.PLAYBACK_TOKEN_SALT, compress=True)


def load_token(token: str | None, purpose: str) -> dict | None:
    if not token:
        return None
    max_signature_age = max(settings.STREAM_TOKEN_TTL, settings.PDF_TOKEN_TTL) + 60
    try:
        payload = signing.loads(
            token,
            salt=settings.PLAYBACK_TOKEN_SALT,
            max_age=max_signature_age,
        )
    except (signing.BadSignature, signing.SignatureExpired, Exception):
        return None

    if not isinstance(payload, dict) or payload.get("p") != purpose:
        return None
    try:
        issued_at = int(payload.get("iat", 0))
    except (TypeError, ValueError):
        return None
    age = time.time() - issued_at
    if age < -120 or age > ttl_for(purpose) + 30:
        return None
    return payload
