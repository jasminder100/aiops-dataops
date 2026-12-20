import os
import secrets

from fastapi import Header, HTTPException


def require_api_key(x_api_key: str | None = Header(default=None)):
    """Guards every action that changes state. Fails closed if no key is configured."""
    expected = os.getenv("ADMIN_API_KEY")
    if not expected:
        raise HTTPException(status_code=503, detail="ADMIN_API_KEY is not configured on the server")
    if not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Missing or invalid API key")


def require_event_secret(x_event_secret: str | None = Header(default=None)):
    """Guards the failure-report endpoint that Airflow calls. Fails closed."""
    expected = os.getenv("EVENT_SHARED_SECRET")
    if not expected:
        raise HTTPException(status_code=503, detail="EVENT_SHARED_SECRET is not configured on the server")
    if not x_event_secret or not secrets.compare_digest(x_event_secret, expected):
        raise HTTPException(status_code=401, detail="Missing or invalid event secret")
