"""Caller identity of a request."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from fastapi import Request

from careevidence.adapters.config import Settings
from careevidence.adapters.signing_keys import HttpSigningKeys
from careevidence.domain.entities import ActorContext
from careevidence.domain.errors import AuthorizationError
from careevidence.security.auth import parse_dev_identity_headers
from careevidence.security.tokens import AccessTokenVerifier, SigningKeys, TokenRules

type Identify = Callable[[Mapping[str, str]], ActorContext]


def open_signing_keys(settings: Settings) -> HttpSigningKeys | None:
    """Prepare the keys of the issuer, or nothing when the login is not configured."""
    return None if settings.oidc_jwks_url is None else HttpSigningKeys(settings.oidc_jwks_url)


def build_identify(settings: Settings, keys: SigningKeys | None) -> Identify:
    """Choose the only way in. With OIDC the development headers are never read."""
    if settings.oidc_issuer is not None and keys is not None:
        rules = TokenRules(settings.oidc_issuer, settings.oidc_audience)
        verifier = AccessTokenVerifier(rules, keys)
        return lambda headers: verifier.verify(headers.get("authorization", ""))
    if settings.refuses_dev_identity:
        raise ValueError("CAREEVIDENCE_OIDC_ISSUER is mandatory for the API in this profile.")
    return lambda headers: parse_dev_identity_headers(
        headers, dev_identity_enabled=settings.enable_dev_identity
    )


def resolve_actor(request: Request) -> ActorContext:
    """Return the authenticated actor or raise ``AuthorizationError``."""
    if len(request.headers.getlist("authorization")) > 1:
        raise AuthorizationError("A valid access token is required.")
    identify: Identify = request.app.state.identify
    return identify(request.headers)
