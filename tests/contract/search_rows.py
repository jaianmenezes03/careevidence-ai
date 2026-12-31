"""Rows for the search tables, with every mandatory column."""

from __future__ import annotations

from typing import Any

from careevidence.domain.fhir import FhirScope
from tests.contract.document_repository_contract import NOW

_CHUNK: dict[str, Any] = {
    "parent_id": "parent_1",
    "sibling_order": 0,
    "text": "Knee pain for six weeks.",
    "sources_json": "[]",
    "chunk_hash": "0" * 64,
    "splitter_version": "1",
    "token_count": 5,
    "content_sha256": "0" * 64,
}
POLICY_CHUNK: dict[str, Any] = {
    **_CHUNK,
    "chunk_id": "policy_chunk_1",
    "embedding": (1.0, 0.0),
    "policy_id": "policy_1",
    "revision": "1",
    "section": "1",
}


def index_row(name: str, kind: str = "patient") -> dict[str, Any]:
    return {
        "index_name": name,
        "alias": name.split("--")[0],
        "kind": kind,
        "schema_version": 1,
        "model_id": "test",
        "dimension": 2,
        "manifest_json": "{}",
        "created_at": NOW,
    }


def patient_chunk(
    index_name: str, scope: FhirScope, chunk_id: str, embedding: tuple[float, ...]
) -> dict[str, Any]:
    return {
        **_CHUNK,
        "index_name": index_name,
        "tenant_id": scope.tenant_id,
        "patient_id": scope.patient_id,
        "chunk_id": chunk_id,
        "embedding": embedding,
        "reference": "DocumentReference/doc.1/_history/1",
        "source_system": "test",
        "document_type": "letter",
        "encounters": [],
        "recorded_at": NOW,
    }
