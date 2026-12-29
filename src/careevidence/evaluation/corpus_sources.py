"""Turn a generated corpus and its policies into the sources that scorers compare with."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from careevidence.domain.fhir import FhirReference, SourcePointer, from_fhir_id
from careevidence.domain.policy import PolicyFamily, PolicyRequirement, PolicyRevision
from careevidence.domain.validation import require
from careevidence.evaluation.sources import FhirContent, Owner, PolicyContent, Source
from careevidence.ingestion.corpus import Corpus, recorded_at
from careevidence.ingestion.policies import PolicyRegistry

type PointerOf = Callable[[dict[str, Any]], SourcePointer]
type SectionHash = Callable[[PolicyFamily, PolicyRevision, PolicyRequirement], str]


def corpus_sources(corpus: Corpus, pointer_of: PointerOf) -> tuple[Source, ...]:
    """Give every version of every record, of all tenants, held-out patients included.

    The owner comes from the corpus. ``pointer_of`` is the function that the running system
    uses, because a citation is compared with its hash. This package cannot import it.
    """
    sources: list[Source] = []
    seen: set[FhirReference] = set()
    for bundle in corpus.bundles:
        owner = Owner(bundle.tenant_id, bundle.patient_id)
        for resource in bundle.resources:
            pointer = pointer_of(resource)
            version = str(resource["meta"]["versionId"])
            reference = FhirReference.parse(
                f"{resource['resourceType']}/{resource['id']}/_history/{version}"
            )
            require(pointer.reference == reference, "The pointer names another record.")
            require(
                pointer.recorded_at == recorded_at(resource),
                "The pointer has another recording date.",
            )
            require(reference not in seen, "The corpus repeats a record version.")
            seen.add(reference)
            sources.append(
                Source(
                    from_fhir_id(reference.resource_id),
                    version,
                    pointer.content_sha256,
                    owner,
                    FhirContent(reference, resource),
                    pointer.recorded_at,
                    pointer.effective_at,
                )
            )
    return tuple(sources)


def policy_sources(registry: PolicyRegistry, section_hash: SectionHash) -> tuple[Source, ...]:
    """Give one source per requirement of every revision, undated revisions included.

    The section is the ID of the requirement. ``section_hash`` comes from whoever indexes
    the policies.
    """
    return tuple(
        Source(
            family.policy_id,
            revision.revision,
            section_hash(family, revision, requirement),
            Owner(),
            PolicyContent(
                family.policy_id,
                revision.revision,
                requirement.requirement_id,
                revision.effective_from,
            ),
        )
        for family in registry.families
        for revision in family.revisions
        for requirement in revision.requirements
    )
