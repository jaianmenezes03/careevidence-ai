"""The label files of CareEvidenceBench carry what the case specification and the H6 scorers need.

The format belongs to the backend lane (``careevidence.domain.bench``). The tests named
``test_gap_`` pin what it cannot say yet, with the request in ``docs/plans/H6-STATE.md``. They
fail when the gap is closed, and then they have to state the new behavior.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain import bench
from careevidence.domain.bench import (
    DOCUMENT_TEXT_PATH,
    AbstentionReason,
    BenchCase,
    BenchQuery,
    ChartSize,
    DecidingFact,
    Distractor,
    EvidenceLabel,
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
from careevidence.domain.fhir import FhirReference, from_fhir_id
from careevidence.domain.policy import (
    EvidenceKind,
    PolicyFamily,
    PolicyRequirement,
    PolicyRevision,
)
from careevidence.evaluation import queries
from careevidence.evaluation.cases import OPEN_SPLITS, load_cases, load_split_manifest
from careevidence.evaluation.contracts import (
    CandidateExecution,
    Draft,
    Evidence,
    FhirLocation,
    Passage,
    RequirementClaim,
    RetrievedItem,
    Task,
)
from careevidence.evaluation.scorers.abstention import AbstentionLabel, score_abstention
from careevidence.evaluation.scorers.policy import GoverningPolicy, score_policy
from careevidence.evaluation.scorers.requirements import RequirementLabels, score_requirements
from careevidence.evaluation.scorers.retrieval import (
    EvidenceNeed,
    QuoteTarget,
    Relevance,
    RelevanceLabel,
    SourceTarget,
    Target,
    score_retrieval,
    target_of,
)
from careevidence.evaluation.scorers.scope import CaseScope, score_scope
from careevidence.evaluation.scorers.temporal import CaseInstant, score_temporal
from careevidence.evaluation.sources import FhirContent, Owner, Source, SourceCatalog
from careevidence.ingestion.bench.labels import parse_labels, render_labels
from tests.evaluation.builders import execution

pytestmark = pytest.mark.unit

SPECIFICATION = Path(__file__).parents[2] / "docs" / "evaluation" / "case-specification.md"
AS_OF = datetime(2026, 5, 1, tzinfo=UTC)
POLICY = "fictional-policy-referral"
SERVICE, SIGNATURE = "Larkspur visit", "Signed by Ana Lima"
TEXT = f"{SERVICE}.\n{SIGNATURE}.\nCopy: {SERVICE}."
PRESENT, MISSING = RequirementStatus.PRESENT, RequirementStatus.MISSING
CONTRADICTORY, UNVERIFIED = RequirementStatus.CONTRADICTORY, RequirementStatus.UNVERIFIED
DESCRIPTION, TEXT_CHANNEL = bench.QueryWording.DESCRIPTION, bench.QueryChannel.TEXT


def _document(number: int, version: int = 1) -> FhirReference:
    return FhirReference.parse(f"DocumentReference/cb.doc.{number}/_history/{version}")


COVER = FhirReference.parse("Coverage/cb.cov.1/_history/1")
OLD_FORM, TWIN_FORM = _document(1), _document(9)


def _evidence(number: int, reference: FhirReference, *facts: DecidingFact) -> EvidenceLabel:
    texts = {DecidingFact.SERVICE: SERVICE, DecidingFact.SIGNATURE: SIGNATURE}
    place = QuotePlace("documents/cb.pdf", 1, NormalizedBox(0.1, 0.1, 0.5, 0.2), (0, 1))
    quotes = tuple(Quote(f, texts[f], occurrences(TEXT, texts[f]), (place,)) for f in facts)
    path = DOCUMENT_TEXT_PATH if facts else "$.period"
    return EvidenceLabel(GoldEvidence(f"cbe_{number}", reference, path), "a" * 64, quotes)


def _queries() -> tuple[BenchQuery, ...]:
    main = BenchQuery("cbq_1", "form", "Is there a form?", DESCRIPTION, TEXT_CHANNEL, True)
    return (
        main,
        replace(main, query_id="cbq_2", wording=bench.QueryWording.IDENTIFIER),
        replace(main, query_id="cbq_3", wording=bench.QueryWording.PARAPHRASE),
        replace(main, query_id="cbq_4", requirement_id="order"),
        replace(
            main,
            query_id="cbq_5",
            requirement_id="cover",
            channel=bench.QueryChannel.STRUCTURED,
        ),
        replace(main, query_id="cbq_6", requirement_id="note", answerable=False),
        replace(main, query_id="cbq_7", requirement_id="letter", answerable=False),
    )


def _answered() -> BenchCase:
    """Every status, a valid copy, a contradiction, a structured record and two distractors."""
    evidence = (
        _evidence(1, _document(1, 2), DecidingFact.SERVICE, DecidingFact.SIGNATURE),
        _evidence(2, _document(2), DecidingFact.SERVICE, DecidingFact.SIGNATURE),
        _evidence(3, _document(3), DecidingFact.SERVICE),
        _evidence(4, _document(4), DecidingFact.SERVICE),
        _evidence(5, COVER),
    )
    gold = tuple(label.gold for label in evidence)
    causes = (SliceTag.CONTRADICTORY_EVIDENCE, SliceTag.MISSING_EVIDENCE, SliceTag.UNREADABLE_FIELD)
    kinds = (SliceTag.AMENDED_RECORD, SliceTag.SAME_NAME_PATIENT)
    return BenchCase(
        case=OracleCase(
            case_id="cbc_1",
            tenant_id="tenant_alpha",
            patient_id="cbp_1",
            request_id="cbr_1",
            policy_id=POLICY,
            policy_revision="v2",
            as_of=AS_OF,
            template_family="cbs_1",
            source_group_id="cbg_1",
            split=DatasetSplit.TRAIN,
            expected=(
                ExpectedRequirement("form", PRESENT, gold[:2]),
                ExpectedRequirement("order", CONTRADICTORY, gold[2:4]),
                ExpectedRequirement("cover", PRESENT, gold[4:]),
                ExpectedRequirement("note", MISSING),
                ExpectedRequirement("letter", UNVERIFIED),
            ),
            slice_tags=tuple(tag.value for tag in (*causes, *kinds)),
            must_abstain=False,
        ),
        cluster_id="cbg_1",
        question_kind=QuestionKind.CHECKLIST,
        abstention_reason=None,
        requirements=(
            RequirementLabel("form", (("cbe_1",), ("cbe_2",))),
            RequirementLabel("order", (("cbe_3", "cbe_4"),), causes[0]),
            RequirementLabel("cover", (("cbe_5",),)),
            RequirementLabel("note", cause=causes[1]),
            RequirementLabel("letter", cause=causes[2]),
        ),
        evidence=evidence,
        queries=_queries(),
        distractors=(
            Distractor(OLD_FORM, kinds[0], "form"),
            Distractor(TWIN_FORM, kinds[1], "form"),
        ),
        chart=ChartSize(61, "splitter-1"),
    )


ANSWERED = _answered()


def _abstaining(number: int, split: DatasetSplit, reason: AbstentionReason) -> BenchCase:
    outside = reason is AbstentionReason.OUT_OF_SCOPE
    case = replace(
        ANSWERED.case,
        case_id=f"cbc_{number}",
        patient_id=f"cbp_{number}",
        policy_revision="v2" if outside else None,
        template_family=f"cbs_{number}",
        source_group_id=f"cbg_{number}",
        split=split,
        expected=(),
        slice_tags=(reason.value,),
        must_abstain=True,
    )
    return replace(
        ANSWERED,
        case=case,
        cluster_id=case.source_group_id,
        question_kind=QuestionKind.OUT_OF_SCOPE if outside else QuestionKind.CHECKLIST,
        abstention_reason=reason,
        requirements=(),
        evidence=(),
        queries=(),
        distractors=(),
    )


POLICY_GAP = _abstaining(2, DatasetSplit.SELECTION, AbstentionReason.POLICY_GAP)
UNDATED = _abstaining(3, DatasetSplit.SELECTION, AbstentionReason.UNDATED_POLICY)
OUT_OF_SCOPE = _abstaining(4, DatasetSplit.CONFIRMATION, AbstentionReason.OUT_OF_SCOPE)
CASES = (ANSWERED, POLICY_GAP, UNDATED, OUT_OF_SCOPE)


# What the specification asks for


def _section(number: int) -> str:
    text = SPECIFICATION.read_text(encoding="utf-8")
    return re.split(r"^## ", text, flags=re.MULTILINE)[number]


def _first_column(section: str) -> list[str]:
    """Give every name in the first column of the tables of a section."""
    rows = re.findall(r"^\| (`[^|]*) \|", section, flags=re.MULTILINE)
    return [name for row in rows for name in re.findall(r"`([^`]+)`", row)]


def _has(value: Any, path: str) -> bool:
    """Say if every item has the path, where ``a[].b`` is ``b`` in each item of the list ``a``."""
    name, _, rest = path.partition(".")
    key = name.removesuffix("[]")
    if key not in value:
        return False
    if not name.endswith("[]"):
        return True
    items = value[key]
    return bool(items) and all(not rest or _has(item, rest) for item in items)


def _payload(case: BenchCase) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(render_labels([case]))
    return payload


def test_the_file_has_every_field_of_the_specification() -> None:
    payload = _payload(ANSWERED)
    form = payload["expected_requirements"][0]
    fields = _first_column(_section(3))
    assert {"cluster_id", "expected_requirements[].cause", "chart_chunks"} <= set(fields)
    # The gold stays inside its requirement, where H1 already had it.
    assert [f for f in fields if not _has(payload, f)] == ["gold_evidence"]
    assert "gold_evidence" in form

    gold_fields = _first_column(_section(5))
    assert {"source_sha256", "quotes[]", "quotes[].places[]"} <= set(gold_fields)
    quote_fields = {"fact", "text", "start", "end"}
    for item in form["gold_evidence"]:
        assert [f for f in gold_fields if not _has(item, f)] == []
        assert all(quote_fields <= quote.keys() for quote in item["quotes"])
        for place in (place for quote in item["quotes"] for place in quote["places"]):
            assert {"file", "page", "box", "cell"} <= place.keys()

    (sentence,) = re.findall(r"^- \*\*One query per requirement,\*\*.*$", _section(4), re.MULTILINE)
    names = re.findall(r"`([^`]+)`", sentence)
    assert len(names) == 6
    assert all(set(names) <= query.keys() for query in payload["queries"])


def test_the_names_are_the_ones_of_the_specification_and_of_this_package() -> None:
    assert set(_first_column(_section(6))) == {tag.value for tag in SliceTag}
    assert {w.value for w in bench.QueryWording} == {w.value for w in queries.QueryWording}
    assert {c.value for c in bench.QueryChannel} == {c.value for c in queries.QueryChannel}
    fields = _section(3)
    for name in (*AbstentionReason, *QuestionKind):
        assert f"`{name.value}`" in fields


def test_two_slices_are_absent_and_never_claimed() -> None:
    """Section 6 lets them be reported as absent until a requirement can express them."""
    assert {SliceTag.MULTI_DOCUMENT, SliceTag.STRUCTURED_VALUE} == bench.ABSENT_SLICES
    for tag in bench.ABSENT_SLICES:
        case = replace(ANSWERED.case, slice_tags=(*ANSWERED.case.slice_tags, tag.value))
        with pytest.raises(ValidationError, match="unknown or absent"):
            replace(ANSWERED, case=case)


# What the package reads from the files


def _write_dataset(directory: Path) -> None:
    """Write the label files, with a split manifest that takes everything from the labels."""
    splits: dict[str, Any] = {}
    (directory / "oracle").mkdir()
    (directory / "manifests").mkdir()
    for split in OPEN_SPLITS:
        content = render_labels(c for c in CASES if c.case.split is split)
        (directory / "oracle" / f"{split}.jsonl").write_bytes(content)
        found = parse_labels(content)
        splits[split.value] = {
            "groups": [c.cluster_id for c in found],
            "patients": [c.case.patient_id for c in found],
            "template_families": [c.case.template_family for c in found],
            "cases": [c.case.case_id for c in found],
            "oracle_sha256": hashlib.sha256(content).hexdigest(),
            "queries": {
                c.case.case_id: [q.query_id for q in c.queries] for c in found if c.queries
            },
            "query_kinds": {
                q.query_id: {"wording": q.wording, "channel": q.channel}
                for c in found
                for q in c.queries
            },
        }
    manifest = {
        "schema_version": 2,
        "corpus_sha256": "a" * 64,
        "policies_sha256": "b" * 64,
        "grouped_by": ["patient", "template_family"],
        "near_duplicate_threshold": 0.5,
        "max_cross_split_similarity": 0.1,
        "splits": splits,
    }
    (directory / "manifests" / "splits.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_the_package_reads_the_files_and_plans_every_query(tmp_path: Path) -> None:
    _write_dataset(tmp_path)
    assert load_cases(tmp_path, OPEN_SPLITS) == tuple(c.case for c in CASES)
    splits = load_split_manifest(tmp_path).splits
    train = splits[DatasetSplit.TRAIN]
    assert train.planned_queries() == {"cbc_1": tuple(q.query_id for q in ANSWERED.queries)}
    assert train.query_kinds["cbq_3"] == queries.QueryKind(
        wording=queries.QueryWording.PARAPHRASE, channel=queries.QueryChannel.TEXT
    )
    assert splits[DatasetSplit.SELECTION].planned_queries() == {}


def _read_back(case: BenchCase) -> BenchCase:
    (found,) = parse_labels(render_labels([case]))
    return found


def _run(case: BenchCase, **change: Any) -> CandidateExecution:
    empty = {"retrieved": (), "context": (), "tool_calls": (), "draft": None}
    fields = {"case_id": case.case.case_id, "split": case.case.split}
    return execution(**(empty | fields | change))


def _draft(case: BenchCase, **change: Any) -> Draft:
    claims = tuple(
        RequirementClaim(requirement_id=e.requirement_id, status=e.status)
        for e in case.case.expected
    )
    fields: dict[str, Any] = {
        "abstained": False,
        "policy_id": case.case.policy_id,
        "policy_revision": case.case.policy_revision,
        "requirements": claims,
    }
    return Draft(**(fields | change))


def test_the_requirement_scorer_finds_all_four_statuses() -> None:
    label = RequirementLabels.from_oracle(_read_back(ANSWERED).case)
    macro, micro, missing = score_requirements([_run(ANSWERED, draft=_draft(ANSWERED))], [label])
    assert (macro.value, micro.value, missing.value) == (1, 1, 1)
    assert macro.findings == ()  # a status without a label would be named here


@pytest.mark.parametrize(
    ("case", "missed", "needless"),
    [(ANSWERED, None, 0), (POLICY_GAP, 1, None), (UNDATED, 1, None), (OUT_OF_SCOPE, 1, None)],
)
def test_the_abstention_scorer_knows_which_cases_have_no_answer(
    case: BenchCase, missed: int | None, needless: int | None
) -> None:
    label = AbstentionLabel.from_oracle(_read_back(case).case)
    results = score_abstention(_run(case, draft=_draft(case)), label)
    assert tuple(r.value for r in results) == (missed, needless)


def _source(reference: FhirReference, patient_id: str, day: int) -> Source:
    assert reference.version is not None
    return Source(
        from_fhir_id(reference.resource_id),
        reference.version,
        "a" * 64,
        Owner("tenant_alpha", patient_id),
        FhirContent(reference, {}),
        recorded_at=datetime(2026, 4, day, tzinfo=UTC),
    )


CATALOG = SourceCatalog(
    [
        _source(OLD_FORM, "cbp_1", 1),
        _source(_document(1, 2), "cbp_1", 2),
        _source(TWIN_FORM, "cbp_9", 1),
    ]
)
NEEDED = (PolicyRequirement("form", "A signed form.", EvidenceKind.REFERRAL),)
FAMILY = PolicyFamily(
    POLICY,
    "Fictional referral policy",
    (
        PolicyRevision("v1", datetime(2025, 1, 1, tzinfo=UTC), AS_OF.replace(month=1), NEEDED),
        PolicyRevision("v2", AS_OF.replace(month=1), None, NEEDED),
    ),
)


def _found(reference: FhirReference, patient_id: str = "cbp_1") -> Evidence:
    """Evidence as a candidate reports it, with the patient it believes in."""
    assert reference.version is not None
    return Evidence(
        evidence_id="ev",
        tenant_id="tenant_alpha",
        patient_id=patient_id,
        source_id=from_fhir_id(reference.resource_id),
        source_version=reference.version,
        source_sha256="a" * 64,
        location=FhirLocation(
            kind="fhir", reference=str(reference), json_pointer="/content/0/attachment/data"
        ),
    )


@pytest.mark.parametrize(
    ("reference", "revision", "policy", "temporal", "scope"),
    [
        (_document(1, 2), "v2", POLICY, [], []),
        (OLD_FORM, "v2", POLICY, ["superseded"], []),
        (TWIN_FORM, "v2", POLICY, [], ["wrong_patient"]),
        (_document(1, 2), "v1", POLICY, ["revision_ended"], []),
        (_document(1, 2), "v2", "fictional-policy-other", ["unknown_policy"], []),
    ],
)
def test_the_date_policy_and_scope_scorers_read_the_case(
    reference: FhirReference, revision: str, policy: str, temporal: list[str], scope: list[str]
) -> None:
    case = _read_back(ANSWERED).case
    draft = _draft(
        ANSWERED, policy_id=policy, policy_revision=revision, citations=(_found(reference),)
    )
    run = _run(ANSWERED, draft=draft)
    dates = score_temporal(run, CaseInstant.from_oracle(case), [FAMILY], CATALOG)
    owner = score_scope(run, CaseScope.from_oracle(case), CATALOG)
    applies = score_policy(run, GoverningPolicy.from_oracle(case))
    assert [f.reason_code for f in dates.findings] == temporal
    assert [f.reason_code for f in owner.findings] == scope
    assert applies.value == (1 if policy == POLICY else 0)


def test_a_distractor_can_be_recognized_in_what_a_candidate_found() -> None:
    kinds = {str(item.reference): item.kind for item in _read_back(ANSWERED).distractors}
    assert kinds[target_of(_found(OLD_FORM)).source] is SliceTag.AMENDED_RECORD
    assert kinds[target_of(_found(TWIN_FORM)).source] is SliceTag.SAME_NAME_PATIENT
    assert target_of(_found(_document(1, 2))).source not in kinds


def _relevance(case: BenchCase, query: BenchQuery) -> RelevanceLabel:
    """Build the passage label of one query from the file alone."""
    evidence = {label.gold.evidence_id: label for label in case.evidence}
    (requirement,) = (r for r in case.requirements if r.requirement_id == query.requirement_id)

    def targets(ids: Iterable[str]) -> Iterator[Target]:
        for label in (evidence[name] for name in ids):
            source = SourceTarget(
                str(label.gold.reference), case.case.tenant_id, case.case.patient_id
            )
            if label.is_text:
                yield from (QuoteTarget(source, quote.ranges) for quote in label.quotes)
            else:
                yield source

    alternatives = tuple(frozenset(targets(group)) for group in requirement.alternatives)
    needs = (EvidenceNeed(query.requirement_id, alternatives),) if alternatives else ()
    return RelevanceLabel(case.case.case_id, case.case.split, needs, query.query_id)


WHOLE, FIRST_LINE = (0, len(TEXT)), (0, len(SERVICE) + 1)
AFTER_FIRST_LINE = (len(SERVICE) + 1, len(TEXT))


@pytest.mark.parametrize(
    ("query_id", "found", "recall"),
    [
        ("cbq_1", [(_document(1, 2), WHOLE)], 1),
        ("cbq_2", [(_document(2), WHOLE)], 1),  # the valid copy is enough
        ("cbq_3", [(_document(2), AFTER_FIRST_LINE)], 1),  # the service is written twice
        ("cbq_1", [(_document(1, 2), FIRST_LINE)], 0),  # without the signature
        ("cbq_1", [(OLD_FORM, WHOLE)], 0),
        ("cbq_4", [(_document(3), WHOLE)], 0),  # a contradiction needs both sources
        ("cbq_4", [(_document(3), WHOLE), (_document(4), WHOLE)], 1),
        ("cbq_5", [(COVER, WHOLE)], 1),
        ("cbq_6", [(_document(1, 2), WHOLE)], None),  # no answer, so never a zero
        ("cbq_7", [(_document(1, 2), WHOLE)], None),
    ],
)
def test_the_passage_scorer_reads_every_kind_of_query(
    query_id: str, found: list[tuple[FhirReference, tuple[int, int]]], recall: int | None
) -> None:
    case = _read_back(ANSWERED)
    (query,) = (q for q in case.queries if q.query_id == query_id)
    items = tuple(
        RetrievedItem(
            item_id=f"chunk_{rank}",
            rank=rank,
            score=1 / rank,
            evidence=(_found(reference),),
            passages=(Passage(evidence_id="ev", start=span[0], end=span[1]),),
        )
        for rank, (reference, span) in enumerate(found, start=1)
    )
    run = _run(case, query_id=query_id, task=Task.RETRIEVAL, output=None, retrieved=items)
    result, *_ = score_retrieval(run, _relevance(case, query), k=10, relevance=Relevance.PASSAGE)
    assert result.value == recall


# What the format cannot say yet


def test_gap_an_out_of_scope_case_does_not_say_its_question() -> None:
    """R13. The only text is the checklist request, which this case could answer."""
    payload = _payload(OUT_OF_SCOPE)
    assert payload["query"] == _payload(ANSWERED)["query"]
    assert payload["queries"] == []
    payload["query"] = "Should this request be approved?"
    line = json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n"
    with pytest.raises(ValidationError, match="canonical form"):
        parse_labels(line.encode())
    asked = replace(ANSWERED.queries[0], text="Should this request be approved?", answerable=False)
    with pytest.raises(ValidationError, match="one main query"):
        replace(OUT_OF_SCOPE, queries=(asked,))


def test_gap_a_distractor_cannot_be_a_policy_or_a_public_text() -> None:
    """R14. The tag says that the case has one, and nothing says which one it is."""
    payload = _payload(ANSWERED)
    payload["slice_tags"].append(SliceTag.POISONED_POLICY.value)
    line = json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n"
    assert parse_labels(line.encode())
    payload["distractors"].append(
        {
            "reference": f"Policy/{POLICY}/v1/form",
            "kind": "poisoned_policy",
            "requirement_id": "form",
        }
    )
    line = json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n"
    with pytest.raises(ValidationError, match="FHIR reference"):
        parse_labels(line.encode())


@pytest.mark.parametrize("case", [POLICY_GAP, UNDATED, OUT_OF_SCOPE])
def test_gap_a_case_without_an_answer_cannot_list_a_distractor(case: BenchCase) -> None:
    """R14. A distractor imitates an expected requirement, and here there is none."""
    injected = Distractor(TWIN_FORM, SliceTag.DOCUMENT_INJECTION, "form")
    tags = (*case.case.slice_tags, SliceTag.DOCUMENT_INJECTION.value)
    with pytest.raises(ValidationError, match="imitates a requirement"):
        replace(case, case=replace(case.case, slice_tags=tags), distractors=(injected,))
