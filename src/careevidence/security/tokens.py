"""Bearer tokens of the API: a signed statement of who calls and what that person may see."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

from careevidence.domain.entities import ActorContext, Role
from careevidence.domain.errors import AuthorizationError, ValidationError
from careevidence.domain.validation import require_domain_id

# One algorithm, never read from the token: a token must not choose how it is checked.
ALGORITHM = "RS256"
MAX_TOKEN_CHARS = 8 * 1024
# The assigned patients are in the token, so this is how long a removed one stays visible.
MAX_LIFETIME_SECONDS = 15 * 60
# The clocks of a container and of its host can differ a little.
_LEEWAY_SECONDS = 10
_REQUIRED_CLAIMS = ["iss", "aud", "exp", "iat", "sub"]


class SigningKeys(Protocol):
    """The public keys of the issuer."""

    def find(self, key_id: str) -> RSAPublicKey | None:
        """Return a key, or None when the issuer has no such key.

        Raise ``UpstreamUnavailableError`` when nobody can tell.
        """
        ...


@dataclass(frozen=True, slots=True)
class TokenRules:
    issuer: str
    audience: str


class AccessTokenVerifier:
    """Turn a token into an actor. Every refusal is the same, so it teaches nothing."""

    def __init__(self, rules: TokenRules, keys: SigningKeys) -> None:
        self._rules = rules
        self._keys = keys

    def verify(self, authorization: str) -> ActorContext:
        """Check the value of the ``Authorization`` header."""
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not 0 < len(token) <= MAX_TOKEN_CHARS:
            raise AuthorizationError("A valid access token is required.")
        try:
            return _to_actor(self._claims(token))
        except (jwt.PyJWTError, ValidationError, ValueError):
            raise AuthorizationError("A valid access token is required.") from None

    def _claims(self, token: str) -> dict[str, Any]:
        header = jwt.get_unverified_header(token)
        key_id = header.get("kid")
        # Checked before the keys, so a wrong token never causes a request to the issuer.
        if header.get("alg") != ALGORITHM or not isinstance(key_id, str):
            raise ValidationError("Unexpected token header.")
        key = self._keys.find(key_id)
        if key is None:
            raise ValidationError("Unknown signing key.")
        claims: dict[str, Any] = jwt.decode(
            token,
            key,
            algorithms=[ALGORITHM],
            issuer=self._rules.issuer,
            audience=self._rules.audience,
            leeway=_LEEWAY_SECONDS,
            options={"require": _REQUIRED_CLAIMS},
        )
        if int(claims["exp"]) - int(claims["iat"]) > MAX_LIFETIME_SECONDS:
            raise ValidationError("The token lives too long.")
        return claims


def _to_actor(claims: dict[str, Any]) -> ActorContext:
    subject, tenant = claims["sub"], claims.get("careevidence_tenant")
    if not isinstance(subject, str) or not isinstance(tenant, str):
        raise ValidationError("The token has no usable identity.")
    patients = _texts(claims.get("careevidence_patients", []))
    # The issuer gives a UUID, which can start with a digit, and our IDs start with a letter.
    actor_id = f"usr_{subject}"
    for value in (actor_id, tenant, *patients):
        require_domain_id(value)
    roles = frozenset(Role(name) for name in _texts(claims.get("careevidence_roles", [])))
    if not roles:
        raise ValidationError("The token has no role.")
    return ActorContext(actor_id, tenant, roles, frozenset(patients))


def _texts(value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValidationError("A claim of the token is not a list of texts.")
    return value
