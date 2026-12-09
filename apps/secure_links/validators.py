from __future__ import annotations

import re
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

# Only web links are accepted. Blocking other schemes keeps a pasted
# ``javascript:`` or ``data:`` value from ending up in a redirect header.
ALLOWED_SCHEMES = ("http", "https")
_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")


def validate_redirect_url(value: str) -> str:
    """Validate any http(s) destination URL.

    The platform is a masked redirector, so the scheme still has to be limited
    to http/https; otherwise a pasted ``javascript:`` URL could reach the
    redirect response. Hosts are intentionally unrestricted so administrators
    can share any kind of link, not just one provider.

    A value without a scheme (for example ``example.com/path``) is treated as
    HTTPS so common pasted links work without editing.
    """
    value = (value or "").strip()
    if not value:
        raise ValidationError("Enter a destination URL.")

    match = _SCHEME_RE.match(value)
    if match:
        if match.group(1).lower() not in ALLOWED_SCHEMES:
            raise ValidationError("Only http:// and https:// links are supported.")
    else:
        value = "https://" + value.lstrip("/")

    validator = URLValidator(schemes=list(ALLOWED_SCHEMES))
    try:
        validator(value)
    except ValidationError:
        raise ValidationError("Enter a valid link, for example https://example.com/path.")

    parts = urlsplit(value)
    if parts.username or parts.password:
        raise ValidationError("The destination URL must not contain credentials.")
    return value
