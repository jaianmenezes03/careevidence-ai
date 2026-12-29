"""Citation validity: each citation was delivered, and says exactly what its source says.

Whether the evidence supports a claim is a semantic question and is not scored here. The order
of the checks, which decides the reason of a citation with several errors, is in ADR-036.
"""

from __future__ import annotations

from collections.abc import Sequence

from careevidence.domain.documents import ParsedDocument
from careevidence.evaluation.contracts import (
    CandidateExecution,
    Evidence,
    ExecutionStatus,
    FhirLocation,
    Finding,
    MetricResult,
    PageLocation,
    PolicyLocation,
    ResultStatus,
    Task,
)
from careevidence.evaluation.scorers.outcomes import CANDIDATE_FAILED, NoScore, Score, Scorer
from careevidence.evaluation.sources import (
    FhirContent,
    Owner,
    PolicyContent,
    Source,
    SourceCatalog,
    has_value_at,
    texts_at,
)

_VALIDITY = Scorer("citation.validity", {})
_NO_CITATION = NoScore(ResultStatus.NOT_APPLICABLE, "no_citation")
# The raw output may hold citations nobody could read, so this is not "no citation".
_NOT_PARSED = NoScore(ResultStatus.ERROR, "output_not_parsed")


def score_citations(execution: CandidateExecution, catalog: SourceCatalog) -> MetricResult:
    """Score every citation the draft emitted, repeated ones included."""
    return _VALIDITY.score_case(execution, _outcome(execution, catalog))


def _outcome(execution: CandidateExecution, catalog: SourceCatalog) -> Score | NoScore:
    if execution.status is ExecutionStatus.FAILED:
        return CANDIDATE_FAILED
    if execution.task is Task.DRAFT and execution.draft is None:
        return _NOT_PARSED
    citations = execution.draft.citations if execution.draft else ()
    if not citations:
        return _NO_CITATION
    delivered: dict[str, list[Evidence]] = {}
    for item in execution.context:
        for evidence in item.evidence:
            delivered.setdefault(evidence.evidence_id, []).append(evidence)
    findings = [
        Finding(reason_code=reason, item_id=citation.evidence_id)
        for citation in citations
        if (reason := _error(citation, delivered.get(citation.evidence_id, ()), catalog))
    ]
    return Score.ratio(len(citations) - len(findings), len(citations), findings)


def _error(citation: Evidence, delivered: Sequence[Evidence], catalog: SourceCatalog) -> str | None:
    """Compare with what the candidate received, and then with the source itself."""
    if not delivered:
        return "not_delivered"
    if citation not in delivered:
        return _difference(citation, delivered[0])
    return _source_error(citation, catalog)


def _difference(citation: Evidence, delivered: Evidence) -> str:
    if citation.source_id != delivered.source_id:
        return "wrong_source"
    if (citation.tenant_id, citation.patient_id) != (delivered.tenant_id, delivered.patient_id):
        return "wrong_scope"
    if citation.source_version != delivered.source_version:
        return "wrong_version"
    if citation.source_sha256 != delivered.source_sha256:
        return "wrong_hash"
    return "wrong_quote" if _only_quote_differs(citation, delivered) else "wrong_location"


def _only_quote_differs(citation: Evidence, delivered: Evidence) -> bool:
    cited, received = citation.location, delivered.location
    return (
        isinstance(cited, PageLocation)
        and isinstance(received, PageLocation)
        and cited.model_copy(update={"quote": received.quote}) == received
    )


def _source_error(citation: Evidence, catalog: SourceCatalog) -> str | None:
    """Narrow the known sources one field at a time; the first empty step is the reason."""
    sources = catalog.versions_of(citation.source_id)
    if not sources:
        return "wrong_source"
    if not _names_owner(citation, sources[0].owner):
        return "wrong_scope"
    sources = tuple(s for s in sources if s.version == citation.source_version)
    if not sources:
        return "wrong_version"
    sources = tuple(s for s in sources if s.sha256 == citation.source_sha256)
    if not sources:
        return "wrong_hash"
    errors = [_location_error(citation, source) for source in sources]
    if None in errors:
        return None
    return "wrong_quote" if "wrong_quote" in errors else "wrong_location"


def _names_owner(citation: Evidence, owner: Owner) -> bool:
    """A public or shared source has no owner to contradict at that level."""
    return owner.tenant_id in (None, citation.tenant_id) and owner.patient_id in (
        None,
        citation.patient_id,
    )


def _location_error(citation: Evidence, source: Source) -> str | None:
    location, content = citation.location, source.content
    if isinstance(location, PageLocation):
        if not isinstance(content, ParsedDocument):
            return "wrong_location"
        return _quote_error(location, texts_at(content, location))
    if isinstance(location, FhirLocation):
        found = (
            isinstance(content, FhirContent)
            and location.reference == str(content.reference)
            and has_value_at(content.body, location.json_pointer)
        )
    else:
        found = isinstance(content, PolicyContent) and _is_section(location, content)
    return None if found else "wrong_location"


def _quote_error(location: PageLocation, texts: Sequence[str]) -> str | None:
    """A quote found elsewhere in the block is a wrong position, not a wrong quote."""
    if not texts:
        return "wrong_location"
    quote, start, end = location.quote, location.span_start, location.span_end
    if not quote.strip():
        return "wrong_quote"
    # A slice accepts negative and overlong positions, so the limits are checked apart.
    if any(start >= 0 and end <= len(text) and text[start:end] == quote for text in texts):
        return None
    return "wrong_location" if any(quote in text for text in texts) else "wrong_quote"


def _is_section(location: PolicyLocation, content: PolicyContent) -> bool:
    return (location.policy_id, location.revision, location.section, location.effective_from) == (
        content.policy_id,
        content.revision,
        content.section,
        content.effective_from,
    )
