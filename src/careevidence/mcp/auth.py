"""Bearer tokens: who the caller is, and nothing about what the caller may do."""

from __future__ import annotations

from dataclasses import dataclass

import jwt
from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, EllipticCurvePublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from mcp.server.auth.provider import AccessToken, TokenVerifier

from careevidence.domain.errors import ValidationError
from careevidence.domain.validation import require, require_domain_id

# One algorithm, never read from the token: a token must not choose how it is checked.
_ALGORITHM = "ES256"
_REQUIRED_CLAIMS = ["iss", "aud", "exp", "iat", "sub"]


@dataclass(frozen=True, slots=True)
class TokenRules:
    """What a token must match. ``audience`` is the URL of this server."""

    issuer: str
    audience: str
    public_key_pem: bytes


class SignedTokenVerifier(TokenVerifier):
    """Checks signature, issuer, audience and expiry. Every failure looks the same."""

    def __init__(self, rules: TokenRules) -> None:
        self._rules = rules
        self._key = _load_key(rules.public_key_pem)

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            claims = jwt.decode(
                token,
                self._key,
                algorithms=[_ALGORITHM],
                issuer=self._rules.issuer,
                audience=self._rules.audience,
                options={"require": _REQUIRED_CLAIMS},
            )
            subject = claims["sub"]
            require_domain_id(subject)
        except (jwt.PyJWTError, ValidationError):
            return None
        return AccessToken(
            token=token,
            client_id=subject,
            scopes=[],
            expires_at=int(claims["exp"]),
            resource=self._rules.audience,
            subject=subject,
            claims={"iss": self._rules.issuer},
        )


def _load_key(pem: bytes) -> EllipticCurvePublicKey:
    try:
        key = load_pem_public_key(pem)
    except ValueError:
        raise ValidationError("The token key is not a public key in PEM format.") from None
    if not isinstance(key, EllipticCurvePublicKey):
        raise ValidationError("The token key must be an elliptic curve key.")
    require(isinstance(key.curve, SECP256R1), "The token key must use the P-256 curve.")
    return key
