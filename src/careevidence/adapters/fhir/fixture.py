"""Deterministic FHIR source backed by the committed corpus files."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from careevidence.adapters.fhir.projection import Resource
from careevidence.adapters.fhir.reader import ScopedFhirReader
from careevidence.domain.fhir import FhirReference, ResourceType, to_fhir_id
from careevidence.ingestion.corpus import Corpus, load_corpus


class FixtureFhirSource:
    """Indexes corpus records the way a FHIR server would serve them."""

    def __init__(self, corpus: Corpus) -> None:
        self._versions: dict[str, dict[str, Resource]] = defaultdict(dict)
        self._by_patient: dict[str, list[Resource]] = defaultdict(list)
        for bundle in corpus.bundles:
            for resource in bundle.resources:
                key = f"{resource['resourceType']}/{resource['id']}"
                self._versions[key][resource["meta"]["versionId"]] = resource
                if bundle.patient_id is not None:
                    self._by_patient[to_fhir_id(bundle.patient_id)].append(resource)

    def read(self, reference: FhirReference) -> Resource | None:
        versions = self._versions.get(str(reference.unversioned()), {})
        version = reference.version or max(versions, key=int, default="")
        return versions.get(version)

    def patient_versions(
        self, patient_id: str, types: Iterable[ResourceType]
    ) -> Iterable[Resource]:
        wanted = {t.value for t in types}
        return [r for r in self._by_patient.get(patient_id, []) if r["resourceType"] in wanted]


def build_fixture_reader(directory: Path) -> ScopedFhirReader:
    """Build a reader over the rendered corpus in ``directory``."""
    return ScopedFhirReader(FixtureFhirSource(load_corpus(directory)))
