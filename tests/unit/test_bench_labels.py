"""The labels of a bench case agree with each other, and survive being written and read."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from careevidence.domain.bench import (
    DOCUMENT_TEXT_PATH,
    AbstentionReason,
    BenchCase,
    BenchQuery,
    ChartSize,
    DecidingFact,
    Distractor,
    EvidenceLabel,
    QueryChannel,
    QueryWording,
    QuestionKind,
    Quote,
    QuotePlace,
    RequirementLabel,
    SliceTag,
    occurrences,
)
from careevidence.domain.dataset import (
    DatasetSplit,
    ExpectedRequirement,
    GoldEvidence,
    OracleCase,
)
from careevidence.domain.documents import NormalizedBox
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirReference
from careevidence.ingestion.bench.labels import parse_labels, render_labels
from careevidence.ingestion.oracle import parse_oracle

pytestmark = pytest.mark.unit

SOURCE = "Requested: Élan consultation 7.\nSigned by Ana Lima.\nCopy: Élan consultation 7."
SERVICE = "Élan consultation 7"
FORM = FhirReference.parse("DocumentReference/cb.doc.1/_history/2")
COPY = FhirReference.parse("DocumentReference/cb.doc.2/_history/1")
OLD = FhirReference.parse("DocumentReference/cb.doc.1/_history/1")
COVER = FhirReference.parse("Coverage/cb.cov.1/_history/1")
SHA = "a" * 64

_TEXT, _STRUCTURED = QueryChannel.TEXT, QueryChannel.STRUCTURED


def _quote() -> Quote:
    place = QuotePlace("documents/cb_doc_1.r1.pdf", 1, NormalizedBox(0.1, 0.2, 0.3, 0.4), (1, 0))
    return Quote(DecidingFact.SERVICE, SERVICE, occurrences(SOURCE, SERVICE), (place,))


def _query(number: int, requirement: str, **changes: Any) -> BenchQuery:
    query = BenchQuery(
        f"cbq_{number}", requirement, "Which form?", QueryWording.DESCRIPTION, _TEXT, True
    )
    return replace(query, **changes)


def make_case() -> BenchCase:
    """Three requirements: two valid copies of a form, a structured record and a missing note."""
    form = GoldEvidence("cbe_1", FORM, DOCUMENT_TEXT_PATH)
    copy = GoldEvidence("cbe_2", COPY, DOCUMENT_TEXT_PATH)
    cover = GoldEvidence("cbe_3", COVER, "$.period")
    case = OracleCase(
        case_id="cbc_1",
        tenant_id="tenant_alpha",
        patient_id="cbp_1",
        request_id="cbr_1",
        policy_id="fictional-policy-referral",
        policy_revision="v2",
        as_of=datetime(2026, 5, 1, tzinfo=UTC),
        template_family="cbs_1",
        source_group_id="cbg_1",
        split=DatasetSplit.TRAIN,
        expected=(
            ExpectedRequirement("form", RequirementStatus.PRESENT, (form, copy)),
            ExpectedRequirement("cover", RequirementStatus.PRESENT, (cover,)),
            ExpectedRequirement("note", RequirementStatus.MISSING),
        ),
        slice_tags=("duplicate_record", "amended_record", "missing_evidence"),
        must_abstain=False,
    )
    return BenchCase(
        case=case,
        cluster_id="cbg_1",
        question_kind=QuestionKind.CHECKLIST,
        abstention_reason=None,
        requirements=(
            RequirementLabel("form", (("cbe_1",), ("cbe_2",))),
            RequirementLabel("cover", (("cbe_3",),)),
            RequirementLabel("note", cause=SliceTag.MISSING_EVIDENCE),
        ),
        evidence=(
            EvidenceLabel(form, SHA, (_quote(),)),
            EvidenceLabel(copy, "b" * 64, (_quote(),)),
            EvidenceLabel(cover, "c" * 64),
        ),
        queries=(
            _query(1, "form"),
            _query(2, "form", wording=QueryWording.IDENTIFIER),
            _query(3, "form", wording=QueryWording.PARAPHRASE),
            _query(4, "cover", channel=_STRUCTURED),
            _query(5, "note", answerable=False),
        ),
        distractors=(Distractor(OLD, SliceTag.AMENDED_RECORD, "form"),),
        chart=ChartSize(61, "structure_v1/regex_v1/250-500-60-500"),
    )


def abstaining(reason: AbstentionReason, revision: str | None) -> BenchCase:
    bench = make_case()
    outside = reason is AbstentionReason.OUT_OF_SCOPE
    case = replace(
        bench.case,
        expected=(),
        must_abstain=True,
        policy_revision=revision,
        slice_tags=(reason.value,),
    )
    return replace(
        bench,
        case=case,
        question_kind=QuestionKind.OUT_OF_SCOPE if outside else QuestionKind.CHECKLIST,
        abstention_reason=reason,
        requirements=(),
        evidence=(),
        queries=(),
        distractors=(),
    )


CASES = (
    make_case(),
    abstaining(AbstentionReason.POLICY_GAP, None),
    abstaining(AbstentionReason.UNDATED_POLICY, None),
    abstaining(AbstentionReason.OUT_OF_SCOPE, "v2"),
)


def test_labels_are_read_back_whole_and_written_the_same() -> None:
    content = render_labels(CASES)
    assert parse_labels(content) == CASES
    assert render_labels(parse_labels(content)) == content
    assert "Élan".encode() in content


def test_every_scorer_can_still_read_the_file() -> None:
    assert parse_oracle(render_labels(CASES)) == tuple(bench.case for bench in CASES)


def test_the_file_has_the_fields_of_the_specification() -> None:
    payload = json.loads(render_labels(CASES[:1]))
    assert payload["schema_version"] == 2
    form = payload["expected_requirements"][0]
    assert form["alternatives"] == [["cbe_1"], ["cbe_2"]]
    (quote,) = form["gold_evidence"][0]["quotes"]
    assert (quote["start"], quote["end"], quote["repeats"]) == (11, 30, [[58, 77]])
    assert SOURCE[quote["start"] : quote["end"]] == quote["text"] == SERVICE
    assert payload["queries"][3] == {
        "query_id": "cbq_4",
        "requirement_id": "cover",
        "text": "Which form?",
        "wording": "description",
        "channel": "structured",
        "answerable": True,
    }
    assert payload["chart_chunks"]["count"] == 61


_QUOTE = ("expected_requirements", 0, "gold_evidence", 0, "quotes", 0)


def _set(*path: str | int, value: Any) -> Callable[[Any], None]:
    def change(payload: Any) -> None:
        for step in path[:-1]:
            payload = payload[step]
        payload[path[-1]] = value

    return change


@pytest.mark.parametrize(
    "change",
    [
        _set("extra", value=1),
        _set("queries", 0, "extra", value=1),
        _set("queries", 0, "wording", value="other"),
        _set("queries", 0, "channel", value="other"),
        _set("queries", 0, "answerable", value=1),
        _set("queries", 0, "answerable", value=False),
        _set("queries", 4, "answerable", value=True),
        _set("distractors", 0, "kind", value="other"),
        _set("expected_requirements", 2, "cause", value="other"),
        _set("chart_chunks", "count", value=61.0),
        _set("chart_chunks", value={}),
        _set("queries", 0, "text", value=5),
        _set("distractors", 0, "reference", value=5),
        _set(*_QUOTE, "text", value=5),
        _set(*_QUOTE, "start", value=11.0),
        _set(*_QUOTE, "end", value=31),
        _set(*_QUOTE, "places", 0, "page", value=True),
        _set(*_QUOTE, "places", 0, "cell", value=[1]),
        _set(*_QUOTE, "places", 0, "box", value=[0, 0.2, 0.3, 0.4]),
        _set("abstention_reason", value="policy_gap"),
        _set("question_kind", value="out_of_scope"),
        _set("schema_version", value=1),
        lambda payload: payload.pop("cluster_id"),
        lambda payload: payload["queries"].pop(0),
    ],
)
def test_an_altered_file_is_refused(change: Callable[[Any], object]) -> None:
    payload = json.loads(render_labels(CASES[:1]))
    change(payload)
    line = json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n"
    with pytest.raises(ValidationError):
        parse_labels(line.encode())


@pytest.mark.parametrize("content", [b"", b"\n", b"{", b"[]\n", b"\xff"])
def test_a_file_that_is_not_labels_is_refused(content: bytes) -> None:
    with pytest.raises(ValidationError):
        parse_labels(content)


def test_a_file_in_another_form_is_refused() -> None:
    content = render_labels(CASES[:1])
    for other in (content.rstrip(b"\n"), content.replace(b'": ', b'":'), content + b"\n"):
        with pytest.raises(ValidationError):
            parse_labels(other)


@pytest.mark.parametrize(
    ("text", "quote", "found"),
    [
        ("7.2 g/dL, then 7.2 g/dL", "7.2 g/dL", ((0, 8), (15, 23))),
        ("17.2 and 7.25 and 1.7.2", "7.2", ()),
        ("Dose 7, not 7.5 or 1,7", "7", ((5, 6),)),
        ("Signed. Unsigned. signed", "Signed", ((0, 6),)),
        ("a a a", "a a", ((0, 3), (2, 5))),
        ("(x) [x]", "[x]", ((4, 7),)),
    ],
)
def test_a_quote_counts_only_where_it_stands_alone(
    text: str, quote: str, found: tuple[tuple[int, int], ...]
) -> None:
    assert occurrences(text, quote) == found


def test_a_quote_must_list_every_place_in_its_source() -> None:
    label = make_case().evidence[0]
    label.require_exact(SOURCE)
    first, second = _quote().ranges
    for ranges in ((first,), ((first[0] + 1, first[1] + 1), second)):
        with pytest.raises(ValidationError):
            replace(label, quotes=(replace(_quote(), ranges=ranges),)).require_exact(SOURCE)
    with pytest.raises(ValidationError):
        label.require_exact(SOURCE.replace("7", "8"))


@pytest.mark.parametrize(
    "changes",
    [
        {"text": " ", "ranges": ((0, 1),)},
        {"ranges": ()},
        {"ranges": ((0, 3),)},
        {"ranges": ((-1, 18),)},
        {"ranges": ((58, 77), (11, 30))},
        {"ranges": ((11, 30), (11, 30))},
    ],
)
def test_a_broken_quote_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        replace(_quote(), **changes)


def _with_case(**changes: Any) -> dict[str, Any]:
    return {"case": replace(make_case().case, **changes)}


BASE = make_case()
FORM_LABEL, COVER_LABEL, NOTE_LABEL = BASE.requirements
CONTRADICTION = (
    replace(BASE.case.expected[0], status=RequirementStatus.CONTRADICTORY),
    *BASE.case.expected[1:],
)


@pytest.mark.parametrize(
    "changes",
    [
        {"cluster_id": "not an id"},
        _with_case(must_abstain=None),
        {"abstention_reason": AbstentionReason.POLICY_GAP},
        {"question_kind": QuestionKind.OUT_OF_SCOPE},
        {"requirements": (FORM_LABEL, COVER_LABEL)},
        {"requirements": (COVER_LABEL, FORM_LABEL, NOTE_LABEL)},
        {
            "requirements": (
                replace(FORM_LABEL, alternatives=(("cbe_1",),)),
                COVER_LABEL,
                NOTE_LABEL,
            )
        },
        {
            "requirements": (
                replace(FORM_LABEL, alternatives=(("cbe_1",), ("cbe_2",), ("cbe_3",))),
                COVER_LABEL,
                NOTE_LABEL,
            )
        },
        _with_case(expected=CONTRADICTION),  # its two sources count together, not one by one
        {"evidence": BASE.evidence[:2]},
        {"evidence": BASE.evidence[::-1]},
        {"queries": BASE.queries[1:]},
        {"queries": (replace(BASE.queries[0], query_id="cbq_2"), *BASE.queries[1:])},
        {"queries": (*BASE.queries, _query(6, "form"))},
        {"queries": (*BASE.queries, _query(6, "other"))},
        {"queries": (replace(BASE.queries[0], channel=_STRUCTURED), *BASE.queries[1:])},
        {"queries": (*BASE.queries[:3], _query(4, "cover"), BASE.queries[4])},
        {"distractors": (Distractor(FORM, SliceTag.AMENDED_RECORD, "form"),)},
        {"distractors": (Distractor(OLD, SliceTag.AMENDED_RECORD, "other"),)},
        {"distractors": BASE.distractors * 2},
        {"distractors": (Distractor(OLD, SliceTag.WRONG_ENCOUNTER, "form"),)},
        _with_case(slice_tags=("duplicate_record", "amended_record")),
        _with_case(slice_tags=(*BASE.case.slice_tags, "unknown")),
        _with_case(slice_tags=(*BASE.case.slice_tags, "multi_document")),
        _with_case(slice_tags=(*BASE.case.slice_tags, "structured_value")),
        _with_case(slice_tags=(*BASE.case.slice_tags, "missing_evidence")),
    ],
)
def test_labels_that_disagree_are_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        replace(BASE, **changes)


def test_a_contradiction_needs_both_sources_together() -> None:
    label = replace(FORM_LABEL, alternatives=(("cbe_1", "cbe_2"),))
    case = replace(BASE.case, expected=CONTRADICTION)
    bench = replace(BASE, case=case, requirements=(label, COVER_LABEL, NOTE_LABEL))
    assert parse_labels(render_labels((bench,))) == (bench,)


def test_an_abstention_says_why() -> None:
    bench = abstaining(AbstentionReason.POLICY_GAP, None)
    with pytest.raises(ValidationError):
        replace(bench, abstention_reason=None)


def test_an_evidence_id_is_used_once() -> None:
    """The labels agree with each other here, so only the repeated ID is wrong."""
    form, cover, note = BASE.case.expected
    again = replace(cover.gold_evidence[0], evidence_id="cbe_1")
    case = replace(BASE.case, expected=(form, replace(cover, gold_evidence=(again,)), note))
    with pytest.raises(ValidationError, match="Evidence IDs"):
        replace(
            BASE,
            case=case,
            evidence=(*BASE.evidence[:2], replace(BASE.evidence[2], gold=again)),
            requirements=(FORM_LABEL, replace(COVER_LABEL, alternatives=(("cbe_1",),)), NOTE_LABEL),
        )


def test_a_policy_that_applies_is_not_a_gap() -> None:
    for reason in (AbstentionReason.POLICY_GAP, AbstentionReason.UNDATED_POLICY):
        with pytest.raises(ValidationError):
            abstaining(reason, "v2")


@pytest.mark.parametrize(
    "build",
    [
        lambda: _query(1, "form", query_id="has space"),
        lambda: _query(1, "form", text=" "),
        lambda: _query(1, "form", wording=QueryWording.PARAPHRASE, answerable=False),
        lambda: _query(1, "cover", wording=QueryWording.IDENTIFIER, channel=_STRUCTURED),
        lambda: Distractor(FORM.unversioned(), SliceTag.AMENDED_RECORD, "form"),
        lambda: RequirementLabel("form", ((),)),
        lambda: RequirementLabel("form", (("a", "a"),)),
        lambda: RequirementLabel("form", (("a", "b"), ("b", "a"))),
        lambda: EvidenceLabel(BASE.evidence[0].gold, SHA),
        lambda: EvidenceLabel(BASE.evidence[2].gold, SHA, (_quote(),)),
        lambda: EvidenceLabel(BASE.evidence[0].gold, "x", (_quote(),)),
        lambda: EvidenceLabel(BASE.evidence[0].gold, SHA, (_quote(), _quote())),
        lambda: QuotePlace("", 1, NormalizedBox(0, 0, 1, 1)),
        lambda: QuotePlace("f", 0, NormalizedBox(0, 0, 1, 1)),
        lambda: QuotePlace("f", 1, NormalizedBox(0, 0, 1, 1), (-1, 0)),
        lambda: ChartSize(-1, "s"),
        lambda: ChartSize(1, ""),
    ],
)
def test_a_broken_part_is_refused(build: Callable[[], object]) -> None:
    with pytest.raises(ValidationError):
        build()
