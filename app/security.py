import hmac

from fastapi import Depends, HTTPException, Security
from fastapi.security import APIKeyHeader

from app.config import Settings
from app.dependencies import get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(
    provided_key: str | None = Security(api_key_header),
    settings: Settings = Depends(get_settings),
) -> None:
    """Enforce mandatory X-API-Key authentication on protected endpoints."""
    if not provided_key or not hmac.compare_digest(provided_key, settings.app_api_key):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")
