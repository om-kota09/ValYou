from __future__ import annotations

import hmac
from collections.abc import Iterator

from fastapi import Header, HTTPException
from sqlalchemy.orm import Session

from valyou.config import get_settings
from valyou.db.session import get_sessionmaker


def get_db() -> Iterator[Session]:
    s = get_sessionmaker()()
    try:
        yield s
    finally:
        s.close()


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    """Server-side admin check. Disabled entirely (403) when no token is configured."""
    token = get_settings().admin_token
    if not token:
        raise HTTPException(
            status_code=403,
            detail="Administrative routes are disabled: set VALYOU_ADMIN_TOKEN on the server to enable them.",
        )
    if not x_admin_token or not hmac.compare_digest(x_admin_token, token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
