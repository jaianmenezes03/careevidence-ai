"""Rules that turn a policy into ordered sub-questions. No model takes part."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from careevidence.agents.graph.model import EdgeKind
from careevidence.agents.planning.model import (
    DateLimit,
    EvidenceSource,
    NoEffectivePolicy,
    RequirementPlan,
    SubQuestion,
)
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import ResourceType
from careevidence.domain.policy import EvidenceKind, PolicyFamily, PolicyRequirement
from careevidence.domain.validation import require, require_aware

# Codes of the fictional code system, as written in the records.
REFERRAL_FORM = "fict-doc-referral"
ORDER_FORM = "fict-doc-order"
VISIT_NOTE = "fict-doc-note"
PRIOR_IMAGING_REPORT = "fict-rep-01"


class _DateRule(StrEnum):
    """How the date of a record relates to the date of the request."""

    LINKED = "linked"  # the link to the request matters, not the date
    BEFORE_REQUEST = "before_request"
    ACTIVE_ON_REQUEST = "active_on_request"


@dataclass(frozen=True, slots=True)
class _Route:
    record_type: ResourceType
    code: str | None
    sources: tuple[EvidenceSource, ...]
    date_rule: _DateRule
    edge_kinds: frozenset[EdgeKind] = frozenset()


def _form(code: str) -> _Route:
    # The graph finds the form of this request. Only its text names the requested service.
    return _Route(
        ResourceType.DOCUMENT_REFERENCE,
        code,
        (EvidenceSource.GRAPH, EvidenceSource.DOCUMENT_SEARCH),
        _DateRule.LINKED,
        frozenset({EdgeKind.RELATED_REQUEST}),
    )


def _record(
    record_type: ResourceType, code: str | None = None, rule: _DateRule = _DateRule.BEFORE_REQUEST
) -> _Route:
    return _Route(record_type, code, (EvidenceSource.FHIR,), rule)


_ROUTES: Mapping[EvidenceKind, _Route] = {
    EvidenceKind.REFERRAL: _form(REFERRAL_FORM),
    EvidenceKind.ORDER_FORM: _form(ORDER_FORM),
    EvidenceKind.CLINICAL_NOTE: _record(ResourceType.DOCUMENT_REFERENCE, VISIT_NOTE),
    EvidenceKind.DIAGNOSTIC_REPORT: _record(ResourceType.DIAGNOSTIC_REPORT, PRIOR_IMAGING_REPORT),
    EvidenceKind.QUESTIONNAIRE: _record(ResourceType.QUESTIONNAIRE_RESPONSE),
    EvidenceKind.COVERAGE_RECORD: _record(ResourceType.COVERAGE, rule=_DateRule.ACTIVE_ON_REQUEST),
}


def decompose(
    family: PolicyFamily, *, requested_at: datetime, as_of: datetime
) -> RequirementPlan | NoEffectivePolicy:
    """Plan the questions of the revision in force at ``as_of``.

    Ages count back from ``requested_at``. A requirement that no route can check is an error, so
    a condition of the policy is never dropped in silence.
    """
    require_aware(requested_at, "requested_at")
    require_aware(as_of, "as_of")
    require(requested_at <= as_of, "The request must be known at as_of.")
    revision = family.resolve(as_of)
    if revision is None:
        undated = tuple(r.revision for r in family.undated_revisions)
        return NoEffectivePolicy(family.policy_id, as_of, undated)
    return RequirementPlan(
        policy_id=family.policy_id,
        revision=revision.revision,
        questions=tuple(
            question
            for requirement in revision.requirements
            for question in _questions(requirement, requested_at)
        ),
    )


def _questions(requirement: PolicyRequirement, requested_at: datetime) -> list[SubQuestion]:
    route = _ROUTES.get(requirement.evidence_kind)
    if route is None:
        raise ValidationError("This kind of evidence has no route.")
    is_document = route.record_type is ResourceType.DOCUMENT_REFERENCE
    require(
        is_document or not requirement.signature_required,
        "Only a document can be checked for a signature.",
    )
    is_active_rule = route.date_rule is _DateRule.ACTIVE_ON_REQUEST
    require(
        requirement.max_age_days is None or not is_active_rule,
        "A record checked for an active period has no age limit.",
    )
    return [
        SubQuestion(
            requirement_id=requirement.requirement_id,
            description=requirement.description,
            source=source,
            record_type=route.record_type,
            record_code=route.code,
            date_limit=_date_limit(route.date_rule, requirement.max_age_days, requested_at),
            active_on=requested_at.astimezone(UTC).date() if is_active_rule else None,
            signature_required=requirement.signature_required,
            edge_kinds=route.edge_kinds if source is EvidenceSource.GRAPH else frozenset(),
        )
        for source in route.sources
    ]


def _date_limit(
    rule: _DateRule, max_age_days: int | None, requested_at: datetime
) -> DateLimit | None:
    if max_age_days is not None:
        return DateLimit(requested_at - timedelta(days=max_age_days), requested_at)
    return DateLimit(None, requested_at) if rule is _DateRule.BEFORE_REQUEST else None
