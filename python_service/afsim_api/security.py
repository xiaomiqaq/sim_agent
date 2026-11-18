from __future__ import annotations

import hmac
import re

from fastapi import Header, HTTPException

from .config import settings


OWNER_ID = re.compile(r"^(?:local|v-[A-Za-z0-9_-]{8,64})$")


def require_internal_token(
    x_internal_token: str | None = Header(default=None),
    x_owner_id: str | None = Header(default=None),
) -> str:
    """Authenticate service-to-service calls and return their project owner."""
    expected = settings.api_token
    if expected is not None and (x_internal_token is None or not hmac.compare_digest(x_internal_token, expected)):
        raise HTTPException(status_code=401, detail="unauthorized")
    owner = x_owner_id or "local"
    if not OWNER_ID.fullmatch(owner):
        raise HTTPException(status_code=401, detail="invalid owner")
    return owner
