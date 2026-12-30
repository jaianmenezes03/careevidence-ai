"""Caller identity of a request."""

from __future__ import annotations

from fastapi import Request

from careevidence.adapters.config import Settings
from careevidence.domain.entities import ActorContext
from careevidence.security.auth import parse_dev_identity_headers


def resolve_actor(request: Request) -> ActorContext:
    """Return the authenticated actor or raise ``AuthorizationError``."""
    settings: Settings = request.app.state.settings
    return parse_dev_identity_headers(
        request.headers,
        dev_identity_enabled=settings.enable_dev_identity,
    )
