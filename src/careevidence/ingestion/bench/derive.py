"""Compute the labels of a cluster from its records, after every document is planted.

The rules that decide a status are the ones of the H1 oracle. This module adds the exact quotes,
the alternatives, the queries and the size of the chart, and it stops when a record contradicts
the plan.
"""

from __future__ import annotations

import base64
import hashlib
from datetime import date, datetime

from careevidence.domain.bench import (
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
    RequirementLabel,
    SliceTag,
    occurrences,
)
from careevidence.domain.dataset import ExpectedRequirement, GoldEvidence, OracleCase
from careevidence.domain.documents import (
    BlockKind,
    DocumentBlock,
    DocumentVersion,
    NormalizedBox,
    PageFrame,
    ParsedDocument,
)
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirReference, ResourceType, from_fhir_id
from careevidence.domain.policy import EvidenceKind, PolicyRequirement
from careevidence.domain.validation import require
from careevidence.ingestion import fhir_builder as fhir
from careevidence.ingestion.bench.corpus import BuiltCluster, request_id_of
from careevidence.ingestion.bench.identity import SERVICES, opaque_id
from careevidence.ingestion.bench.plan import RequestPlan
from careevidence.ingestion.bench.policies import BenchPolicies, PolicyView, policy_id_of
from careevidence.ingestion.bench.queries import describe, identify, paraphrase
from careevidence.ingestion.bench.styles import DocumentValues
from careevidence.ingestion.chunking import SplitterConfig, split_document
from careevidence.ingestion.corpus import recorded_at, state_at
from careevidence.ingestion.oracle import Candidate, Review, judge, review_request
from careevidence.ingestion.synthea import Resource, canonical_sha256

DENSE_CHART_CHUNKS = 50  # The candidate pool of H3; a dense chart has more than this.
_DOCUMENT = ResourceType.DOCUMENT_REFERENCE.value
_FORM_CODES = frozenset({fhir.REFERRAL_FORM_CODE, fhir.ORDER_FORM_CODE})
_PAGE = PageFrame(1, 600, 800)


def document_text(resource: Resource) -> str:
    return base64.b64decode(resource["content"][0]["attachment"]["data"]).decode("utf-8")


def source_sha256(resource: Resource) -> str:
    """Hash the text of a document, or the canonical JSON of any other record."""
    if resource["resourceType"] == _DOCUMENT:
        return hashlib.sha256(document_text(resource).encode("utf-8")).hexdigest()
    return canonical_sha256([resource])


def chart_chunks(records: list[Resource]) -> ChartSize:
    """Count the chunks of the visible documents, one paragraph for each line of text."""
    chunks = 0
    for resource in records:
        if resource["resourceType"] == _DOCUMENT and resource["status"] == "current":
            parents = split_document(_version(resource), _parsed(document_text(resource)))
            chunks += sum(len(parent.children) for parent in parents)
    return ChartSize(chunks, SplitterConfig().version)


def _version(resource: Resource) -> DocumentVersion:
    text = document_text(resource).encode("utf-8")
    return DocumentVersion(
        tenant_id=resource["meta"]["tag"][0]["code"],
        patient_id=from_fhir_id(resource["subject"]["reference"].split("/")[1]),
        document_id=from_fhir_id(resource["id"]),
        version_id=f"v{resource['meta']['versionId']}",
        content_sha256=hashlib.sha256(text).hexdigest(),
        media_type="text/plain",
        size_bytes=len(text),
        recorded_at=recorded_at(resource),
    )


def _parsed(text: str) -> ParsedDocument:
    lines = [line for line in text.splitlines() if line.strip()]
    height = 1 / len(lines)
    blocks = tuple(
        DocumentBlock(
            f"b{index}",
            BlockKind.PARAGRAPH,
            1,
            NormalizedBox(0.0, index * height, 1.0, min(1.0, (index + 1) * height)),
            line,
        )
        for index, line in enumerate(lines)
    )
    return ParsedDocument("bench_text_v1", (_PAGE,), blocks)


def _reference(resource: Resource) -> FhirReference:
    return FhirReference(
        ResourceType(resource["resourceType"]), resource["id"], resource["meta"]["versionId"]
    )


class _CaseDeriver:
    """Derives one case. Every ID starts from the case, so cases never share one."""

    def __init__(
        self, cluster: BuiltCluster, request: RequestPlan, policies: BenchPolicies
    ) -> None:
        self._cluster = cluster
        self._plan = request
        self._records = state_at(cluster.bundle_of(request.patient), request.as_of)
        self._review: Review = review_request(self._records, request_id_of(cluster.plan, request))
        second_plan = cluster.plan.patient_of(request).second_plan
        self._policy_id = policy_id_of(request.family, second_plan=second_plan)
        self._family = policies.registry.get(self._policy_id)
        self._revision = self._family.resolve(request.as_of)
        self._view = PolicyView(policies, self._policy_id, request.as_of, self._review)
        self._names = {
            f"Practitioner/{resource['id']}": (
                f"Dr. {resource['name'][0]['given'][0]} {resource['name'][0]['family']}"
            )
            for _, resource in cluster.practitioners
        }
        self._chart = chart_chunks(self._records)
        self._evidence: list[EvidenceLabel] = []
        self._queries: list[BenchQuery] = []

    def derive(self) -> BenchCase:
        self._check_signatures()
        reason = self._abstention()
        requirements = () if reason or self._revision is None else self._revision.requirements
        expected, labels = [], []
        for index, requirement in enumerate(requirements):
            found, label = self._judge(index, requirement)
            expected.append(found)
            labels.append(label)
        self._check_tags(labels)
        distractors = self._distractors(requirements, expected)
        plan = self._cluster.plan
        case = OracleCase(
            case_id=self._id("cbc"),
            tenant_id=self._cluster.bundle_of(self._plan.patient).tenant_id,
            patient_id=self._cluster.patient_id(self._plan.patient),
            request_id=request_id_of(plan, self._plan),
            policy_id=self._policy_id,
            policy_revision=None if self._revision is None else self._revision.revision,
            as_of=self._plan.as_of,
            template_family=plan.style_id,
            source_group_id=opaque_id("cbg", plan.number),
            split=plan.split,
            expected=tuple(expected),
            slice_tags=self._tags(reason, labels, distractors),
            must_abstain=reason is not None,
        )
        return BenchCase(
            case=case,
            cluster_id=case.source_group_id,
            question_kind=self._plan.question,
            abstention_reason=reason,
            requirements=tuple(labels),
            evidence=tuple(self._evidence),
            queries=tuple(self._queries),
            distractors=distractors,
            chart=self._chart,
        )

    def _id(self, prefix: str, *parts: object) -> str:
        return opaque_id(prefix, self._cluster.plan.number, self._plan.key, *parts)

    def _abstention(self) -> AbstentionReason | None:
        if self._plan.question is QuestionKind.OUT_OF_SCOPE:
            return AbstentionReason.OUT_OF_SCOPE
        if self._revision is not None:
            return None
        undated = bool(self._family.undated_revisions)
        return AbstentionReason.UNDATED_POLICY if undated else AbstentionReason.POLICY_GAP

    def _check_signatures(self) -> None:
        """The text and the record must agree on the signature of every visible form."""
        for resource in self._records:
            if resource["resourceType"] == _DOCUMENT and (
                resource["type"]["coding"][0]["code"] in _FORM_CODES
            ):
                line = self._signature_line(resource)
                signed = line is not None and bool(occurrences(document_text(resource), line))
                require(
                    signed == ("authenticator" in resource),
                    "The text and the record disagree on a signature.",
                )

    def _check_tags(self, labels: list[RequirementLabel]) -> None:
        """Stop when the records do not have a difficulty that the plan claims."""
        for tag in self._plan.tags:
            require(self._view.holds(tag), f"The case does not have the slice {tag.value}.")
        copies = any(len(label.alternatives) > 1 for label in labels)
        require(
            copies == (SliceTag.DUPLICATE_RECORD in self._plan.tags),
            "A requirement has more than one valid source, and only a duplicate explains it.",
        )
        indirect = any(
            "related" not in self._source(item).get("context", {})
            for item in self._evidence
            if any(quote.fact is DecidingFact.SERVICE for quote in item.quotes)
        )
        require(
            indirect == (SliceTag.MULTI_HOP in self._plan.tags),
            "A form is found through its encounter, and only a multi-hop case has that.",
        )

    def _source(self, label: EvidenceLabel) -> Resource:
        return next(r for r in self._records if _reference(r) == label.gold.reference)

    def _signature_line(self, resource: Resource) -> str | None:
        signer = (resource.get("authenticator") or resource["author"][0])["reference"]
        style, written_on = self._cluster.style, _day(resource["date"])
        values = DocumentValues("", written_on, self._names[signer], "", written_on, "")
        return style.signature(values, signed=True)

    def _judge(
        self, index: int, requirement: PolicyRequirement
    ) -> tuple[ExpectedRequirement, RequirementLabel]:
        status, candidates = judge(self._review, requirement)
        gold = []
        for order, candidate in enumerate(candidates):
            item = GoldEvidence(
                self._id("cbe", index, order), _reference(candidate.resource), candidate.json_path
            )
            gold.append(item)
            self._evidence.append(self._label(item, candidate, requirement))
        cause = self._plan.causes.get(requirement.evidence_kind)
        require(
            (cause is None) == (status is RequirementStatus.PRESENT),
            "A status has a cause when evidence is missing or contradictory, and only then.",
        )
        ids = tuple(item.evidence_id for item in gold)
        alone = status is RequirementStatus.PRESENT
        alternatives = tuple((i,) for i in ids) if alone else (ids,) if ids else ()
        self._add_queries(index, requirement, self._evidence[len(self._evidence) - len(gold) :])
        expected = ExpectedRequirement(requirement.requirement_id, status, tuple(gold))
        return expected, RequirementLabel(requirement.requirement_id, alternatives, cause)

    def _label(
        self, gold: GoldEvidence, candidate: Candidate, requirement: PolicyRequirement
    ) -> EvidenceLabel:
        resource = candidate.resource
        if resource["resourceType"] != _DOCUMENT:
            return EvidenceLabel(gold, source_sha256(resource))
        facts: dict[DecidingFact, str] = {}
        if candidate.claim is not None:
            facts[DecidingFact.SERVICE] = candidate.claim
        if requirement.signature_required:
            facts[DecidingFact.SIGNATURE] = self._signature_line(resource) or ""
        if requirement.max_age_days is not None:
            facts[DecidingFact.DATE] = self._cluster.style.format_date(_day(resource["date"]))
        text = document_text(resource)
        quotes = tuple(Quote(f, quote, occurrences(text, quote)) for f, quote in facts.items())
        return EvidenceLabel(gold, source_sha256(resource), quotes)

    def _add_queries(
        self, index: int, requirement: PolicyRequirement, evidence: list[EvidenceLabel]
    ) -> None:
        service = SERVICES[self._plan.family][self._plan.service]
        is_text = requirement.evidence_kind in _TEXT_EVIDENCE
        texts = {QueryWording.DESCRIPTION: describe(requirement, self._review.service)}
        if evidence and is_text and self._is_dense:
            numbers = {self._number(label) for label in evidence}
            if len(numbers) == 1:
                texts[QueryWording.IDENTIFIER] = identify(numbers.pop())
            quotes = [quote.text for label in evidence for quote in label.quotes]
            texts[QueryWording.PARAPHRASE] = paraphrase(
                requirement.evidence_kind, service.team, quotes, self._names.values()
            )
        self._queries += [
            BenchQuery(
                query_id=self._id("cbq", index, wording),
                requirement_id=requirement.requirement_id,
                text=text,
                wording=wording,
                channel=QueryChannel.TEXT if is_text else QueryChannel.STRUCTURED,
                answerable=bool(evidence),
            )
            for wording, text in texts.items()
        ]

    def _number(self, label: EvidenceLabel) -> str:
        """Read the number printed on the document, which its style writes in one way."""
        return self._cluster.style.read_number(document_text(self._source(label)))

    @property
    def _is_dense(self) -> bool:
        return self._chart.chunks > DENSE_CHART_CHUNKS

    def _distractors(
        self,
        requirements: tuple[PolicyRequirement, ...],
        expected: list[ExpectedRequirement],
    ) -> tuple[Distractor, ...]:
        found = []
        for planted in self._cluster.distractors:
            if planted.case != self._plan.key:
                continue
            imitated = [
                (requirement, label)
                for requirement, label in zip(requirements, expected, strict=True)
                if requirement.evidence_kind is planted.evidence
            ]
            if len(imitated) != 1:
                raise ValidationError("A distractor imitates one requirement of its case.")
            requirement, label = imitated[0]
            gold = {item.reference for item in label.gold_evidence}
            require(planted.reference not in gold, "A distractor satisfies its requirement.")
            found.append(
                Distractor(planted.reference, planted.imitation.kind, requirement.requirement_id)
            )
        return tuple(found)

    def _tags(
        self,
        reason: AbstentionReason | None,
        labels: list[RequirementLabel],
        distractors: tuple[Distractor, ...],
    ) -> tuple[str, ...]:
        """Join the planned tags with the ones that the labels show, in a fixed order."""
        tags = set(self._plan.tags)
        tags |= {label.cause for label in labels if label.cause is not None}
        tags |= {item.kind for item in distractors}
        if reason is not None:
            tags.add(SliceTag(reason.value))
        if self._is_dense:
            tags.add(SliceTag.DENSE_CHART)
        wordings = {query.wording for query in self._queries}
        if QueryWording.IDENTIFIER in wordings:
            tags.add(SliceTag.IDENTIFIER_QUERY)
        if QueryWording.PARAPHRASE in wordings:
            tags.add(SliceTag.PARAPHRASE_QUERY)
        return tuple(tag.value for tag in SliceTag if tag in tags)


_TEXT_EVIDENCE = frozenset(
    {EvidenceKind.REFERRAL, EvidenceKind.ORDER_FORM, EvidenceKind.CLINICAL_NOTE}
)


def _day(value: str) -> date:
    return datetime.fromisoformat(value).date()


def derive_cluster(cluster: BuiltCluster, policies: BenchPolicies) -> tuple[BenchCase, ...]:
    """Label every case of a cluster."""
    return tuple(
        _CaseDeriver(cluster, request, policies).derive() for request in cluster.plan.cases
    )
