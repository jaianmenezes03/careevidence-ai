"""Document, chunk, evidence and ingestion-state invariants."""

from __future__ import annotations

from dataclasses import fields, replace
from datetime import UTC, datetime
from itertools import product
from typing import Any

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from careevidence.domain.documents import (
    BlockKind,
    BoxOrigin,
    ChildChunk,
    DocumentBlock,
    DocumentState,
    DocumentVersion,
    NormalizedBox,
    PageFrame,
    ParentChunk,
    ParsedDocument,
    RowSpan,
    TableCell,
    TextSpan,
    advance_state,
)
from careevidence.domain.errors import ValidationError
from careevidence.domain.evidence import (
    EvidenceRef,
    FhirLocator,
    PageLocator,
    PolicyLocator,
)
from careevidence.domain.fhir import FhirReference, ResourceType

T0 = datetime(2026, 5, 1, tzinfo=UTC)
SHA = "a" * 64
BOX = NormalizedBox(0.1, 0.2, 0.3, 0.4)
VERSION = DocumentVersion(
    tenant_id="tenant_alpha",
    patient_id="patient_syn_01",
    document_id="doc_syn_001_01",
    version_id="v1",
    content_sha256=SHA,
    media_type="application/pdf",
    size_bytes=10,
    recorded_at=T0,
)
QUOTE = "Signature: signed"
PAGE = PageLocator(page=1, box=BOX, quote=QUOTE, span_start=5, span_end=5 + len(QUOTE))
PAGE_REF = EvidenceRef(
    tenant_id="tenant_alpha",
    patient_id="patient_syn_01",
    source_id="doc_syn_001_01",
    source_version="v1",
    source_sha256=SHA,
    locator=PAGE,
)
CELL = TableCell(row=1, column=1, text="7.2", box=BOX, confidence=0.99)
BLOCK = DocumentBlock("block_1", BlockKind.PARAGRAPH, 1, BOX, "Some text")
CHILD = ChildChunk(
    "chunk_1", "parent_1", 0, "Some text", (TextSpan("block_1", 0, 9),), SHA, "splitter_v1", 2
)

unit = st.floats(min_value=0, max_value=1, allow_nan=False)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("rotation", "expected"),
    [
        (0, (0.1, 0.2, 0.3, 0.4)),
        (90, (0.6, 0.1, 0.8, 0.3)),
        (180, (0.7, 0.6, 0.9, 0.8)),
        (270, (0.2, 0.7, 0.4, 0.9)),
    ],
)
def test_box_follows_clockwise_page_rotation(
    rotation: int, expected: tuple[float, float, float, float]
) -> None:
    frame = PageFrame(1, width=200, height=100, rotation=rotation)
    top_left = NormalizedBox.from_page((20, 20, 60, 40), frame, BoxOrigin.TOP_LEFT)
    bottom_left = NormalizedBox.from_page((20, 60, 60, 80), frame, BoxOrigin.BOTTOM_LEFT)
    assert top_left.as_tuple() == pytest.approx(expected)
    assert bottom_left.as_tuple() == pytest.approx(expected)


@pytest.mark.unit
@given(
    corners=st.tuples(unit, unit, unit, unit),
    rotation=st.sampled_from([0, 90, 180, 270]),
    origin=st.sampled_from(list(BoxOrigin)),
    size=st.tuples(st.floats(10, 5000), st.floats(10, 5000)),
)
def test_property_any_box_on_the_page_stays_on_the_page_with_its_area(
    corners: tuple[float, float, float, float],
    rotation: int,
    origin: BoxOrigin,
    size: tuple[float, float],
) -> None:
    x0, x1 = sorted((corners[0], corners[2]))
    y0, y1 = sorted((corners[1], corners[3]))
    assume(x1 - x0 > 1e-3 and y1 - y0 > 1e-3)
    width, height = size
    points = (x0 * width, y0 * height, x1 * width, y1 * height)
    box = NormalizedBox.from_page(points, PageFrame(1, width, height, rotation), origin)
    left, top, right, bottom = box.as_tuple()
    assert 0 <= left < right <= 1
    assert 0 <= top < bottom <= 1
    assert (right - left) * (bottom - top) == pytest.approx((x1 - x0) * (y1 - y0), rel=1e-6)


@pytest.mark.unit
@pytest.mark.parametrize(
    "box",
    [
        (0.3, 0.2, 0.1, 0.4),
        (0.1, 0.2, 0.1, 0.4),
        (-0.1, 0, 1, 1),
        (0, 0, 1, 1.1),
        (float("nan"), 0, 1, 1),
        (0, 0, float("inf"), 1),
    ],
)
def test_invalid_boxes_are_rejected(box: tuple[float, float, float, float]) -> None:
    with pytest.raises(ValidationError):
        NormalizedBox(*box)


@pytest.mark.unit
def test_box_outside_the_page_is_an_error_not_a_clamp() -> None:
    frame = PageFrame(1, 200, 100)
    with pytest.raises(ValidationError):
        NormalizedBox.from_page((20, 20, 260, 40), frame, BoxOrigin.TOP_LEFT)


@pytest.mark.unit
def test_rounding_error_at_the_page_edge_is_absorbed() -> None:
    frame = PageFrame(1, 200, 100)
    box = NormalizedBox.from_page((-1e-8, 0, 200 + 1e-8, 100), frame, BoxOrigin.TOP_LEFT)
    assert box.as_tuple() == (0, 0, 1, 1)


ALLOWED = {
    (DocumentState.INCOMPLETE, DocumentState.UNEMBEDDED),
    (DocumentState.INCOMPLETE, DocumentState.FAILED),
    (DocumentState.FAILED, DocumentState.INCOMPLETE),
    (DocumentState.UNEMBEDDED, DocumentState.INCOMPLETE),
}


@pytest.mark.unit
@pytest.mark.parametrize(("current", "target"), product(DocumentState, DocumentState))
def test_only_listed_transitions_are_allowed(current: DocumentState, target: DocumentState) -> None:
    if (current, target) in ALLOWED:
        assert advance_state(current, target) is target
    else:
        with pytest.raises(ValidationError):
            advance_state(current, target)


@pytest.mark.security
def test_no_transition_reaches_ready_before_embeddings_exist() -> None:
    assert all(target is not DocumentState.READY for _, target in ALLOWED)
    for state in DocumentState:
        with pytest.raises(ValidationError):
            advance_state(state, DocumentState.READY)


@pytest.mark.security
def test_object_key_is_derived_from_scope_version_and_hash() -> None:
    assert VERSION.object_key == f"tenant_alpha/doc_syn_001_01/v1/{SHA}"
    assert replace(VERSION, tenant_id="tenant_beta").object_key != VERSION.object_key


BAD_VERSIONS: list[dict[str, Any]] = [
    {"tenant_id": ""},
    {"tenant_id": "../tenant_beta"},
    {"document_id": "doc/../../x"},
    {"version_id": "v1/.."},
    {"patient_id": "patient 1"},
    {"content_sha256": "A" * 64},
    {"content_sha256": SHA + "\n"},
    {"size_bytes": 0},
    {"media_type": ""},
    {"recorded_at": datetime(2026, 5, 1)},
    {"effective_at": datetime(2026, 5, 1)},
    {"supersedes": "v1"},
    {"supersedes": "../v0"},
]


@pytest.mark.security
@pytest.mark.parametrize("change", BAD_VERSIONS)
def test_unsafe_document_versions_are_rejected(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        replace(VERSION, **change)


@pytest.mark.unit
def test_low_confidence_cells_need_review_and_unknown_confidence_does_not_pass() -> None:
    assert not CELL.needs_review
    assert replace(CELL, confidence=0.5).needs_review
    assert replace(CELL, confidence=None).needs_review


INVALID_PARTS: list[tuple[Any, dict[str, Any]]] = [
    (CELL, {"row": -1}),
    (CELL, {"column": -1}),
    (CELL, {"confidence": 1.1}),
    (BLOCK, {"page": 0}),
    (BLOCK, {"text": " "}),
    (BLOCK, {"block_id": ""}),
    (BLOCK, {"kind": BlockKind.TABLE}),
    (BLOCK, {"cells": (CELL,)}),
    (BLOCK, {"kind": BlockKind.TABLE, "cells": (CELL, CELL)}),
    (CHILD, {"sibling_order": -1}),
    (CHILD, {"text": ""}),
    (CHILD, {"sources": ()}),
    (CHILD, {"chunk_hash": "x"}),
    (CHILD, {"splitter_version": ""}),
    (CHILD, {"token_count": 0}),
    (TextSpan("block_1", 0, 9), {"end": 0}),
    (TextSpan("block_1", 0, 9), {"start": -1}),
    (RowSpan("block_1", 1, 2), {"last_row": 0}),
    (RowSpan("block_1", 1, 2), {"first_row": -1}),
    (PAGE, {"page": 0}),
    (PAGE, {"quote": ""}),
    (PAGE, {"span_start": -1}),
    (PAGE, {"span_end": PAGE.span_end + 1}),
    (PAGE, {"cell": (0, -1)}),
    (PageFrame(1, 10, 10), {"rotation": 45}),
    (PageFrame(1, 10, 10), {"width": 0}),
    (PageFrame(1, 10, 10), {"height": float("nan")}),
    (PageFrame(1, 10, 10), {"number": 0}),
]


@pytest.mark.unit
@pytest.mark.parametrize(("valid", "change"), INVALID_PARTS)
def test_invalid_parts_are_rejected(valid: Any, change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        replace(valid, **change)


@pytest.mark.unit
def test_parsed_document_rejects_unknown_pages_and_duplicates() -> None:
    page = PageFrame(1, 10, 10)
    assert ParsedDocument("parser_v1", (page,), (BLOCK,)).blocks == (BLOCK,)
    for pages, blocks in [
        ((), ()),
        ((page, page), ()),
        ((page,), (replace(BLOCK, page=2),)),
        ((page,), (BLOCK, BLOCK)),
    ]:
        with pytest.raises(ValidationError):
            ParsedDocument("parser_v1", pages, blocks)


@pytest.mark.unit
def test_parent_keeps_its_children_in_order() -> None:
    second = replace(CHILD, chunk_id="chunk_2", sibling_order=1)
    parent = ParentChunk("parent_1", "Referral", "Some text", (CHILD, second))
    assert parent.children == (CHILD, second)
    for children in [(), (second, CHILD), (CHILD, CHILD), (replace(CHILD, parent_id="parent_2"),)]:
        with pytest.raises(ValidationError):
            replace(parent, children=children)


FHIR_LOCATOR = FhirLocator(FhirReference(ResourceType.OBSERVATION, "obs.1", "2"), "/valueQuantity")
POLICY_LOCATOR = PolicyLocator("referral", "2026-01", "signed-referral", T0)


@pytest.mark.security
def test_evidence_id_is_derived_and_cannot_be_supplied() -> None:
    assert "evidence_id" not in {field.name for field in fields(EvidenceRef)}
    with pytest.raises(TypeError):
        replace(PAGE_REF, evidence_id="ev_chosen_by_model")  # type: ignore[call-arg]
    assert PAGE_REF.evidence_id == replace(PAGE_REF).evidence_id
    assert PAGE_REF.evidence_id.startswith("ev_")


@pytest.mark.security
@pytest.mark.parametrize(
    "change",
    [
        {"tenant_id": "tenant_beta"},
        {"patient_id": "patient_syn_02"},
        {"source_id": "doc_syn_001_02"},
        {"source_version": "v2"},
        {"source_sha256": "b" * 64},
        {"locator": replace(PAGE, page=2)},
        {"locator": replace(PAGE, box=NormalizedBox(0.1, 0.2, 0.3, 0.5))},
        {"locator": replace(PAGE, quote="signature: signed")},
        {"locator": replace(PAGE, span_start=6, span_end=PAGE.span_end + 1)},
        {"locator": replace(PAGE, cell=(0, 1))},
        {"locator": FHIR_LOCATOR},
        {"locator": POLICY_LOCATOR},
    ],
)
def test_any_change_of_source_or_location_changes_the_evidence_id(change: dict[str, Any]) -> None:
    assert replace(PAGE_REF, **change).evidence_id != PAGE_REF.evidence_id


@pytest.mark.unit
@pytest.mark.parametrize("pointer", ["", "valueQuantity", "/a~2b", "/a~"])
def test_invalid_json_pointers_are_rejected(pointer: str) -> None:
    with pytest.raises(ValidationError):
        replace(FHIR_LOCATOR, json_pointer=pointer)


@pytest.mark.unit
def test_fhir_and_policy_locators_need_a_version_and_an_aware_date() -> None:
    with pytest.raises(ValidationError):
        FhirLocator(FhirReference(ResourceType.OBSERVATION, "obs.1"), "/status")
    with pytest.raises(ValidationError):
        replace(POLICY_LOCATOR, section="")
    with pytest.raises(ValidationError):
        replace(POLICY_LOCATOR, effective_from=datetime(2026, 1, 1))


@pytest.mark.security
def test_document_text_never_appears_in_repr() -> None:
    table = replace(BLOCK, kind=BlockKind.TABLE, cells=(replace(CELL, text="secret-cell"),))
    values = [
        replace(BLOCK, text="secret-block"),
        table,
        replace(CHILD, text="secret-child"),
        ParentChunk("parent_1", "secret-title", "secret-parent", (CHILD,)),
        PAGE_REF,
    ]
    for value in values:
        assert "secret" not in repr(value)
        assert QUOTE not in repr(value)
