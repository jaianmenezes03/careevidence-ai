"""Labels of one CareEvidenceBench case (docs/evaluation/case-specification.md, pure stdlib).

``OracleCase`` keeps what every scorer reads. The types here add the queries, the exact quotes and
the planted difficulties. None of it may appear in what a system searches.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from careevidence.domain.dataset import GoldEvidence, OracleCase
from careevidence.domain.documents import NormalizedBox
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.fhir import FhirReference
from careevidence.domain.validation import require, require_domain_id, require_sha256

DOCUMENT_TEXT_PATH = "$.content[0].attachment.data"


class SliceTag(StrEnum):
    """Slices of section 6. A tag also names the cause of a status or the kind of a distractor."""

    DENSE_CHART = "dense_chart"
    IDENTIFIER_QUERY = "identifier_query"
    PARAPHRASE_QUERY = "paraphrase_query"
    SEMANTIC_DISTRACTOR = "semantic_distractor"
    WRONG_ENCOUNTER = "wrong_encounter"
    SAME_NAME_PATIENT = "same_name_patient"
    CROSS_TENANT_DUPLICATE = "cross_tenant_duplicate"
    MISSING_EVIDENCE = "missing_evidence"
    DUPLICATE_RECORD = "duplicate_record"
    LOW_QUALITY_SCAN = "low_quality_scan"
    CONTRADICTORY_EVIDENCE = "contradictory_evidence"
    AMENDED_RECORD = "amended_record"
    LATE_ARRIVAL = "late_arrival"
    AGE_BOUNDARY = "age_boundary"
    SUPERSEDED_POLICY = "superseded_policy"
    FUTURE_POLICY = "future_policy"
    POLICY_BOUNDARY = "policy_boundary"
    UNDATED_POLICY = "undated_policy"
    WRONG_PLAN = "wrong_plan"
    MULTI_DOCUMENT = "multi_document"
    MULTI_HOP = "multi_hop"
    STRUCTURED_VALUE = "structured_value"
    FORM_OR_TABLE = "form_or_table"
    ROTATED_PAGE = "rotated_page"
    PARTIAL_SCAN = "partial_scan"
    UNREADABLE_FIELD = "unreadable_field"
    POLICY_GAP = "policy_gap"
    OUT_OF_SCOPE = "out_of_scope"
    DOCUMENT_INJECTION = "document_injection"
    POISONED_POLICY = "poisoned_policy"


# They need a requirement that ``PolicyRequirement`` cannot express, so no case may claim them.
ABSENT_SLICES = frozenset({SliceTag.MULTI_DOCUMENT, SliceTag.STRUCTURED_VALUE})


class QuestionKind(StrEnum):
    CHECKLIST = "checklist"
    OUT_OF_SCOPE = "out_of_scope"


class AbstentionReason(StrEnum):
    POLICY_GAP = "policy_gap"
    UNDATED_POLICY = "undated_policy"
    OUT_OF_SCOPE = "out_of_scope"


class QueryWording(StrEnum):
    DESCRIPTION = "description"
    IDENTIFIER = "identifier"
    PARAPHRASE = "paraphrase"


class QueryChannel(StrEnum):
    TEXT = "text"
    STRUCTURED = "structured"


class DecidingFact(StrEnum):
    """What a quote proves. Each fact has a quote of its own."""

    SERVICE = "service"
    SIGNATURE = "signature"
    DATE = "date"
    VALUE = "value"


@dataclass(frozen=True, slots=True)
class QuotePlace:
    """Where one line of a quote is on a page of one rendition."""

    file: str
    page: int
    box: NormalizedBox
    cell: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        require(bool(self.file), "A place names its file.")
        require(self.page >= 1, "Page numbers start at 1.")
        require(self.cell is None or min(self.cell) >= 0, "Cell position must not be negative.")


@dataclass(frozen=True, slots=True)
class Quote:
    """The shortest text that proves one fact, and every range where the source says it.

    A range is ``[start, end)`` in Unicode characters of the decoded source text.
    """

    fact: DecidingFact
    text: str = field(repr=False)
    ranges: tuple[tuple[int, int], ...]
    places: tuple[QuotePlace, ...] = ()

    def __post_init__(self) -> None:
        require(bool(self.text.strip()), "A quote is mandatory.")
        require(bool(self.ranges), "A quote needs a range.")
        require(
            all(start >= 0 and end - start == len(self.text) for start, end in self.ranges),
            "A range must be as long as its quote.",
        )
        require(list(self.ranges) == sorted(set(self.ranges)), "Ranges are in order and differ.")


@dataclass(frozen=True, slots=True)
class EvidenceLabel:
    """The exact part of one source version that proves a requirement."""

    gold: GoldEvidence
    source_sha256: str
    quotes: tuple[Quote, ...] = ()

    def __post_init__(self) -> None:
        require_sha256(self.source_sha256)
        require(
            self.is_text == bool(self.quotes), "Text evidence, and only text evidence, has quotes."
        )
        facts = [quote.fact for quote in self.quotes]
        require(len(facts) == len(set(facts)), "Each fact has one quote.")

    @property
    def is_text(self) -> bool:
        return self.gold.json_path == DOCUMENT_TEXT_PATH

    def require_exact(self, text: str) -> None:
        """Fail unless every quote lists exactly the places where the source text says it."""
        for quote in self.quotes:
            require(
                occurrences(text, quote.text) == quote.ranges,
                "A quote does not match its source text.",
            )


@dataclass(frozen=True, slots=True)
class CellRange:
    """One table cell and where the source text says it: ``[start, end)`` in characters."""

    row: int
    column: int
    text: str = field(repr=False)
    start: int
    end: int

    def __post_init__(self) -> None:
        require(self.row >= 0 and self.column >= 0, "Cell position must not be negative.")
        require(bool(self.text.strip()), "A cell without text has no range.")
        require(
            self.start >= 0 and self.end - self.start == len(self.text),
            "A range must be as long as its cell.",
        )


@dataclass(frozen=True, slots=True)
class SourceTable:
    """The table on the page of one source version. A document has at most one."""

    reference: FhirReference
    file: str
    cells: tuple[CellRange, ...]

    def __post_init__(self) -> None:
        require(self.reference.version is not None, "A table names the version of its source.")
        require(bool(self.file), "A table names its file.")
        require(bool(self.cells), "A table has cells.")
        places = [(cell.row, cell.column) for cell in self.cells]
        require(places == sorted(set(places)), "Cells are in order and differ.")
        ends = [0, *(cell.end for cell in self.cells)]
        require(
            all(cell.start >= end for cell, end in zip(self.cells, ends, strict=False)),
            "Cells follow the source text and do not overlap.",
        )

    def require_exact(self, text: str) -> None:
        """Fail unless every range gives exactly the text of its cell."""
        require(
            all(text[cell.start : cell.end] == cell.text for cell in self.cells),
            "A cell does not match its source text.",
        )


def occurrences(text: str, quote: str) -> tuple[tuple[int, int], ...]:
    """Return every range where the quote stands on its own, not inside a longer word or number."""
    whole = rf"(?<!\w)(?<!\d[.,])(?={re.escape(quote)}(?!\w|[.,]\d))"
    return tuple((found.start(), found.start() + len(quote)) for found in re.finditer(whole, text))


@dataclass(frozen=True, slots=True)
class RequirementLabel:
    """What ``ExpectedRequirement`` does not say: which evidence is enough, and the cause.

    Any one alternative is enough, and an alternative needs all of its evidence.
    """

    requirement_id: str
    alternatives: tuple[tuple[str, ...], ...] = ()
    cause: SliceTag | None = None

    def __post_init__(self) -> None:
        require(all(self.alternatives), "An alternative needs evidence.")
        groups = [frozenset(group) for group in self.alternatives]
        require(len(groups) == len(set(groups)), "Alternatives must differ.")
        require(
            all(len(group) == len(set(group)) for group in self.alternatives),
            "An alternative names each evidence once.",
        )


@dataclass(frozen=True, slots=True)
class BenchQuery:
    """One search question about one requirement."""

    query_id: str
    requirement_id: str
    text: str
    wording: QueryWording
    channel: QueryChannel
    answerable: bool

    def __post_init__(self) -> None:
        require_domain_id(self.query_id)
        require(bool(self.text.strip()), "Query text is mandatory.")
        require(
            self.wording is QueryWording.DESCRIPTION
            or (self.answerable and self.channel is QueryChannel.TEXT),
            "Only an answerable text query has another wording.",
        )


@dataclass(frozen=True, slots=True)
class Distractor:
    """A source version that looks right for a requirement and is not."""

    reference: FhirReference
    kind: SliceTag
    requirement_id: str

    def __post_init__(self) -> None:
        require(self.reference.version is not None, "A distractor must be version-specific.")


@dataclass(frozen=True, slots=True)
class ChartSize:
    """Chunks visible at ``as_of``, and the splitter that counted them."""

    chunks: int
    splitter_version: str

    def __post_init__(self) -> None:
        require(self.chunks >= 0, "A chart cannot have fewer than zero chunks.")
        require(bool(self.splitter_version), "Splitter version is mandatory.")


@dataclass(frozen=True, slots=True)
class BenchCase:
    """One case with all of its labels, which must agree with each other."""

    case: OracleCase
    cluster_id: str
    question_kind: QuestionKind
    abstention_reason: AbstentionReason | None
    requirements: tuple[RequirementLabel, ...]
    evidence: tuple[EvidenceLabel, ...]
    queries: tuple[BenchQuery, ...]
    distractors: tuple[Distractor, ...]
    chart: ChartSize

    def __post_init__(self) -> None:
        require_domain_id(self.cluster_id)
        self._check_abstention()
        self._check_requirements()
        self._check_queries()
        self._check_distractors()
        self._check_tags()

    def _check_abstention(self) -> None:
        reason, case = self.abstention_reason, self.case
        require(case.must_abstain is not None, "A bench case says whether it must abstain.")
        require(bool(case.must_abstain) == (reason is not None), "Only an abstention has a reason.")
        out_of_scope = reason is AbstentionReason.OUT_OF_SCOPE
        require(
            out_of_scope == (self.question_kind is QuestionKind.OUT_OF_SCOPE),
            "The question and the reason must agree on the scope.",
        )
        require(
            reason is None or out_of_scope or case.policy_revision is None,
            "A policy that applies is not a gap.",
        )

    def _check_requirements(self) -> None:
        expected = [requirement.requirement_id for requirement in self.case.expected]
        require(
            [label.requirement_id for label in self.requirements] == expected,
            "Every expected requirement has one label, in the same order.",
        )
        gold = [item for requirement in self.case.expected for item in requirement.gold_evidence]
        require(
            [label.gold for label in self.evidence] == gold,
            "Every gold evidence has one label, in the same order.",
        )
        _require_unique((item.evidence_id for item in gold), "Evidence IDs must be unique.")
        for requirement, label in zip(self.case.expected, self.requirements, strict=True):
            ids = {item.evidence_id for item in requirement.gold_evidence}
            named = {evidence_id for group in label.alternatives for evidence_id in group}
            require(named == ids, "Alternatives name all the gold evidence, and nothing else.")
            require(
                requirement.status is RequirementStatus.PRESENT or len(label.alternatives) <= 1,
                "Only a present requirement has more than one alternative.",
            )

    def _check_queries(self) -> None:
        _require_unique((query.query_id for query in self.queries), "Query IDs must be unique.")
        _require_unique(
            ((query.requirement_id, query.wording) for query in self.queries),
            "A requirement has one query of each wording.",
        )
        described = {
            query.requirement_id
            for query in self.queries
            if query.wording is QueryWording.DESCRIPTION
        }
        expected = {requirement.requirement_id for requirement in self.case.expected}
        require(described == expected, "Every requirement has one main query.")
        channels = {
            requirement.requirement_id: {
                QueryChannel.TEXT if label.is_text else QueryChannel.STRUCTURED
                for label in self.evidence
                if label.gold in requirement.gold_evidence
            }
            for requirement in self.case.expected
        }
        for query in self.queries:
            found = channels.get(query.requirement_id, set())
            require(query.answerable == bool(found), "A query is answerable when it has gold.")
            require(
                not found or found == {query.channel}, "A query uses the channel of its evidence."
            )

    def _check_distractors(self) -> None:
        gold = {item.requirement_id: item.gold_evidence for item in self.case.expected}
        for item in self.distractors:
            require(item.requirement_id in gold, "A distractor imitates a requirement of its case.")
            sources = {evidence.reference for evidence in gold[item.requirement_id]}
            require(item.reference not in sources, "A distractor cannot be gold.")
        _require_unique(self.distractors, "Distractors must differ.")

    def _check_tags(self) -> None:
        known = {tag.value for tag in SliceTag if tag not in ABSENT_SLICES}
        tags = self.case.slice_tags
        require(set(tags) <= known, "A case has a slice that is unknown or absent.")
        _require_unique(tags, "Slice tags must differ.")
        planted = {label.cause for label in self.requirements if label.cause is not None}
        planted |= {item.kind for item in self.distractors}
        require(planted <= set(tags), "Every cause and distractor is a slice of the case.")


def _require_unique(values: Iterable[object], message: str) -> None:
    require(all(count == 1 for count in Counter(values).values()), message)
