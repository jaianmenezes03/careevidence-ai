"""Rules of the derived copies, checked before any backend sees them."""

from __future__ import annotations

import pytest

from careevidence.domain.errors import ValidationError
from careevidence.domain.projections import ProjectedEntity, ProjectionKind, ProjectionRecord

pytestmark = pytest.mark.unit

RECORD = ProjectionRecord(ProjectionKind.CHUNK, "v1/c1", {"text": "synthetic"})


def test_a_withdrawn_entity_has_no_records() -> None:
    assert ProjectedEntity("doc", 2, tombstoned=True).records == ()
    with pytest.raises(ValidationError, match="withdrawn entity has no records"):
        ProjectedEntity("doc", 2, (RECORD,), tombstoned=True)


def test_a_record_appears_once_for_each_kind() -> None:
    same_id = ProjectionRecord(ProjectionKind.DOCUMENT_VERSION, RECORD.record_id, {})
    assert len(ProjectedEntity("doc", 1, (RECORD, same_id)).records) == 2
    with pytest.raises(ValidationError, match="Duplicate projected record"):
        ProjectedEntity("doc", 1, (RECORD, RECORD))


@pytest.mark.parametrize(("entity_id", "version"), [("", 1), ("doc", 0)])
def test_an_entity_needs_an_id_and_a_version(entity_id: str, version: int) -> None:
    with pytest.raises(ValidationError):
        ProjectedEntity(entity_id, version)
