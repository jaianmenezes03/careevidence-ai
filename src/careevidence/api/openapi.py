"""OpenAPI document with the shared error schema and the development identity."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from careevidence.api.problems import ProblemDetails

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


def _identity_schemes() -> dict[str, Any]:
    return {
        scheme: {
            "type": "apiKey",
            "in": "header",
            "name": header,
            "description": f"{meaning} {_NOTE}",
        }
        for scheme, (header, meaning) in _HEADERS.items()
    }


def _complete(document: dict[str, Any]) -> None:
    components = document.setdefault("components", {})
    components.setdefault("schemas", {})["ProblemDetails"] = ProblemDetails.model_json_schema()
    components["securitySchemes"] = _identity_schemes()
    security: list[dict[str, list[str]]] = [
        {name: [] for name in names} for names in (_HEADERS, _REQUIRED)
    ]
    for path, operations in document["paths"].items():
        if path.startswith("/v1/"):
            for operation in operations.values():
                operation["security"] = security


class CareEvidenceAPI(FastAPI):
    """FastAPI application whose OpenAPI document also covers errors and identity."""

    def openapi(self) -> dict[str, Any]:
        """Generate the document once and complete it."""
        if self.openapi_schema is None:
            _complete(super().openapi())
        return super().openapi()
