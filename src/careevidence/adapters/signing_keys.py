"""The public keys of the OIDC issuer, read over HTTP and kept for a short time."""

from __future__ import annotations

import time
from collections.abc import Callable
from threading import Lock

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

from careevidence.domain.errors import UpstreamUnavailableError
from careevidence.security.tokens import ALGORITHM
from careevidence.telemetry.logging import get_logger

_FRESH_SECONDS = 5 * 60
# During an outage of the issuer, keys that were good a moment ago still work.
_USABLE_SECONDS = 60 * 60
_RETRY_SECONDS = 10
_TIMEOUT_SECONDS = 5
_MIN_KEY_BITS = 2048
_log = get_logger("careevidence.identity")


class HttpSigningKeys:
    """Implements ``SigningKeys`` and ``HealthCheckPort``.

    The address comes from the settings. Redirects are not followed, and nothing in a token can
    change where the keys come from.
    """

    name = "identity"

    def __init__(
        self,
        url: str,
        *,
        transport: httpx.BaseTransport | None = None,
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        self._url = url
        self._transport = transport
        self._timer = timer
        self._lock = Lock()
        self._keys: dict[str, RSAPublicKey] = {}
        self._read_at: float | None = None
        self._tried_at: float | None = None

    def find(self, key_id: str) -> RSAPublicKey | None:
        with self._lock:
            if key_id not in self._keys or not self._is_younger_than(_FRESH_SECONDS):
                self._refresh()
            if not self._is_younger_than(_USABLE_SECONDS):
                raise UpstreamUnavailableError
            return self._keys.get(key_id)

    def is_ready(self) -> bool:
        with self._lock:
            if not self._is_younger_than(_FRESH_SECONDS):
                self._refresh()
            return self._is_younger_than(_USABLE_SECONDS)

    def _is_younger_than(self, seconds: float) -> bool:
        return self._read_at is not None and self._timer() - self._read_at < seconds

    def _refresh(self) -> None:
        """Read the keys again, unless that was just tried. A failure keeps the old ones."""
        now = self._timer()
        if self._tried_at is not None and now - self._tried_at < _RETRY_SECONDS:
            return
        self._tried_at = now
        try:
            with httpx.Client(transport=self._transport, timeout=_TIMEOUT_SECONDS) as client:
                response = client.get(self._url)
                response.raise_for_status()
                keys = _signing_keys(response.json())
        except (httpx.HTTPError, httpx.InvalidURL, jwt.PyJWTError, ValueError) as error:
            _log.error("signing_keys_unavailable", error=type(error).__name__)
            return
        self._keys, self._read_at = keys, now


def _signing_keys(document: object) -> dict[str, RSAPublicKey]:
    """Keep only the keys that may sign our tokens. An issuer also publishes other ones."""
    if not isinstance(document, dict) or not isinstance(document.get("keys"), list):
        raise ValueError("The issuer did not send a key set.")
    found: dict[str, RSAPublicKey] = {}
    for entry in document["keys"]:
        if (
            not isinstance(entry, dict)
            or entry.get("kty") != "RSA"
            or entry.get("use", "sig") != "sig"
            or entry.get("alg", ALGORITHM) != ALGORITHM
            or not isinstance(entry.get("kid"), str)
        ):
            continue
        key = jwt.PyJWK(entry, algorithm=ALGORITHM).key
        if isinstance(key, RSAPublicKey) and key.key_size >= _MIN_KEY_BITS:
            found[entry["kid"]] = key
    if not found:
        raise ValueError("The issuer has no key that can sign a token.")
    return found
