"""OpenAPI document with the shared error schema and the two ways to identify a caller."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from careevidence.api.problems import ProblemDetails, problem_responses

_NOTE = "Development only, refused at startup in staging and public profiles."
_HEADERS = {
    "DevActor": ("X-Dev-Actor-Id", "Identifier of the caller."),
    "DevTenant": ("X-Dev-Tenant-Id", "Tenant of the caller."),
    "DevRoles": ("X-Dev-Roles", "Comma-separated roles."),
    "DevPatients": (
        "X-Dev-Patients",
        "Comma-separated assigned patients. Optional; without it no patient is visible.",
    ),
}
_REQUIRED = ("DevActor", "DevTenant", "DevRoles")
_LOGIN = "Login"


def _identity_schemes() -> dict[str, Any]:
    login = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
        "description": "Access token of the OIDC issuer. The only way in outside local tests.",
    }
    headers = {
        scheme: {
            "type": "apiKey",
            "in": "header",
            "name": header,
            "description": f"{meaning} {_NOTE}",
        }
        for scheme, (header, meaning) in _HEADERS.items()
    }
    return {_LOGIN: login, **headers}


def _complete(document: dict[str, Any]) -> None:
    components = document.setdefault("components", {})
    components.setdefault("schemas", {})["ProblemDetails"] = ProblemDetails.model_json_schema()
    components["securitySchemes"] = _identity_schemes()
    security: list[dict[str, list[str]]] = [
        {name: [] for name in names} for names in ((_LOGIN,), _HEADERS, _REQUIRED)
    ]
    for path, operations in document["paths"].items():
        if path.startswith("/v1/"):
            for operation in operations.values():
                operation["security"] = security
                # Any route needs the keys of the issuer to check a token.
                unavailable = problem_responses(502)[502]
                operation["responses"].setdefault("502", unavailable)


class CareEvidenceAPI(FastAPI):
    """FastAPI application whose OpenAPI document also covers errors and identity."""

    def openapi(self) -> dict[str, Any]:
        """Generate the document once and complete it."""
        if self.openapi_schema is None:
            _complete(super().openapi())
        return super().openapi()
