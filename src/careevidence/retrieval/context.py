"""Turn ranked chunks into a small, citable context for one authorized search.

A citation always points to the ranked chunk. Neighbouring text only helps to read it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from careevidence.domain.errors import UpstreamDataError
from careevidence.domain.evidence import EvidenceRef, FhirLocator, PolicyLocator
from careevidence.domain.fhir import FhirScope, from_fhir_id
from careevidence.domain.validation import require
from careevidence.retrieval.contracts import IndexedChunk
from careevidence.retrieval.scope import (
    PatientSearchScope,
    PatientSource,
    SearchScope,
    Source,
    Visibility,
)

# Text of a DocumentReference. Page positions replace it when parsed documents are indexed.
_DOCUMENT_TEXT = "/content/0/attachment/data"
_IN_SCOPE = frozenset({Visibility.VISIBLE, Visibility.UNDATED})


class SiblingPort(Protocol):
    """Reads every chunk of one parent. The adapter filters by scope inside the engine."""

    def siblings(self, scope: SearchScope, parent_id: str) -> Sequence[IndexedChunk]: ...


@dataclass(frozen=True, slots=True)
class ContextConfig:
    """Evidence budget. The defaults add no neighbours and do not spread sources."""

    max_chunks: int = 8
    max_tokens: int = 4_000
    max_per_source: int | None = None
    neighbours: int = 0

    def __post_init__(self) -> None:
        require(self.max_chunks >= 1 and self.max_tokens >= 1, "Context budget must be positive.")
        require(
            self.max_per_source is None or self.max_per_source >= 1,
            "Source limit must be positive.",
        )
        require(self.neighbours >= 0, "Neighbour count must not be negative.")


class OmissionReason(StrEnum):
    CHUNK_LIMIT = "chunk_limit"
    TOKEN_LIMIT = "token_limit"  # noqa: S105


@dataclass(frozen=True, slots=True)
class Omission:
    """A ranked chunk that did not fit in the budget."""

    chunk_id: str
    reason: OmissionReason


@dataclass(frozen=True, slots=True)
class Passage:
    """One cited chunk, its evidence reference and the neighbours read with it."""

    item: IndexedChunk
    rank: int
    visibility: Visibility
    evidence: EvidenceRef
    before: tuple[IndexedChunk, ...] = ()
    after: tuple[IndexedChunk, ...] = ()


@dataclass(frozen=True, slots=True)
class EvidenceContext:
    """Passages in rank order, with what was left out."""

    passages: tuple[Passage, ...]
    omitted: tuple[Omission, ...]
    token_count: int

    @property
    def no_evidence(self) -> bool:
        """True only when the search found nothing, not when nothing fitted."""
        return not self.passages and not self.omitted


def build_context(
    scope: SearchScope,
    ranked: Sequence[IndexedChunk],
    siblings: SiblingPort,
    *,
    patient: FhirScope,
    config: ContextConfig | None = None,
) -> EvidenceContext:
    """Choose passages within the budget, best first, and expand them if configured.

    ``patient`` is who the evidence is for. A policy belongs to nobody, so its reference
    carries the patient of the request.
    """
    config = config or ContextConfig()
    require(
        not isinstance(scope, PatientSearchScope) or scope.patient == patient,
        "Evidence and search must be for the same patient.",
    )
    ids = [item.chunk.chunk_id for item in ranked]
    require(len(ids) == len(set(ids)), "A chunk can be ranked only once.")
    for item in ranked:
        _require_in_scope(scope, item)

    chosen, omitted = _choose(ranked, config)
    tokens = sum(ranked[index].chunk.token_count for index in chosen)
    used = {ids[index] for index in chosen}
    passages: list[Passage] = []
    for index in chosen:
        item = ranked[index]
        before: list[IndexedChunk] = []
        after: list[IndexedChunk] = []
        if config.neighbours:
            family = _family(scope, item, siblings)
            position = family.index(item)
            sides = [(before, -1), (after, 1)]
            for distance in range(1, config.neighbours + 1):
                for side, step in tuple(sides):
                    place = position + step * distance
                    near = family[place] if 0 <= place < len(family) else None
                    if (
                        near is None
                        or near.chunk.chunk_id in used
                        or tokens + near.chunk.token_count > config.max_tokens
                    ):
                        sides.remove((side, step))  # never leave a gap in the text
                        continue
                    side.append(near)
                    used.add(near.chunk.chunk_id)
                    tokens += near.chunk.token_count
        passages.append(
            Passage(
                item=item,
                rank=index + 1,
                visibility=scope.visibility(item.source),
                evidence=evidence_for(item.source, patient),
                before=tuple(reversed(before)),
                after=tuple(after),
            )
        )
    return EvidenceContext(tuple(passages), omitted, tokens)


def evidence_for(source: Source, patient: FhirScope) -> EvidenceRef:
    """Reference to the exact source version, for the patient of the request."""
    if isinstance(source, PatientSource):
        reference = source.pointer.reference
        require(patient.owns(source.tenant_id, source.patient_id), "Evidence is out of scope.")
        return EvidenceRef(
            tenant_id=source.tenant_id,
            patient_id=source.patient_id,
            source_id=from_fhir_id(reference.resource_id),
            source_version=str(reference.version),
            source_sha256=source.pointer.content_sha256,
            locator=FhirLocator(reference, _DOCUMENT_TEXT),
        )
    if source.effective_from is None:
        raise UpstreamDataError
    return EvidenceRef(
        tenant_id=patient.tenant_id,
        patient_id=patient.patient_id,
        source_id=source.policy_id,
        source_version=source.revision,
        source_sha256=source.content_sha256,
        locator=PolicyLocator(
            source.policy_id, source.revision, source.section, source.effective_from
        ),
    )


def _choose(
    ranked: Sequence[IndexedChunk], config: ContextConfig
) -> tuple[list[int], tuple[Omission, ...]]:
    """Take chunks by rank. Those over the source limit get only the places left at the end."""
    chosen: list[int] = []
    omitted: dict[int, OmissionReason] = {}
    postponed: list[int] = []
    per_source: Counter[Source] = Counter()
    tokens = 0

    def take(index: int) -> None:
        nonlocal tokens
        size = ranked[index].chunk.token_count
        if len(chosen) >= config.max_chunks:
            omitted[index] = OmissionReason.CHUNK_LIMIT
        elif tokens + size > config.max_tokens:
            omitted[index] = OmissionReason.TOKEN_LIMIT
        else:
            chosen.append(index)
            per_source[ranked[index].source] += 1
            tokens += size

    for index, item in enumerate(ranked):
        if config.max_per_source is not None and per_source[item.source] >= config.max_per_source:
            postponed.append(index)
        else:
            take(index)
    for index in postponed:
        take(index)
    return sorted(chosen), tuple(
        Omission(ranked[i].chunk.chunk_id, omitted[i]) for i in sorted(omitted)
    )


def _family(
    scope: SearchScope, item: IndexedChunk, siblings: SiblingPort
) -> tuple[IndexedChunk, ...]:
    """Chunks of the same parent in reading order.

    They must have the same source as ``item``, which the scope has already accepted.
    """
    family = tuple(
        sorted(siblings.siblings(scope, item.chunk.parent_id), key=lambda i: i.chunk.sibling_order)
    )
    for other in family:
        if other.chunk.parent_id != item.chunk.parent_id or other.source != item.source:
            raise UpstreamDataError
    if [i.chunk.sibling_order for i in family] != list(range(len(family))) or item not in family:
        raise UpstreamDataError
    return family


def _require_in_scope(scope: SearchScope, item: IndexedChunk) -> None:
    if scope.visibility(item.source) not in _IN_SCOPE:
        raise UpstreamDataError
