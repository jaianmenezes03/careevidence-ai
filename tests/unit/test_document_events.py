"""Outbox event identity and validation."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from careevidence.domain.documents import DocumentState
from careevidence.domain.errors import ValidationError
from careevidence.domain.events import DocumentEvent, DocumentEventType

pytestmark = pytest.mark.unit

EVENT = DocumentEvent(
    event_type=DocumentEventType.PARSED,
    tenant_id="tenant_alpha",
    patient_id="patient_1",
    document_id="doc_1",
    version_id="v1",
    content_sha256="a" * 64,
    state=DocumentState.INCOMPLETE,
    projection_version=2,
    occurred_at=datetime(2026, 5, 1, tzinfo=UTC),
)


def test_event_id_depends_only_on_the_document_and_its_projection_version() -> None:
    assert replace(EVENT, event_type=DocumentEventType.CHUNKED).event_id == EVENT.event_id
    changes: list[dict[str, Any]] = [
        {"tenant_id": "tenant_beta"},
        {"document_id": "doc_2"},
        {"projection_version": 3},
    ]
    ids = {replace(EVENT, **change).event_id for change in changes} | {EVENT.event_id}
    assert len(ids) == 4
    assert all(len(event_id) <= 64 for event_id in ids)


@pytest.mark.parametrize(
    "change",
    [
        {"patient_id": "Jane Doe"},
        {"content_sha256": "short"},
        {"projection_version": 0},
        {"occurred_at": datetime(2026, 5, 1)},
    ],
)
def test_invalid_events_are_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        replace(EVENT, **change)
