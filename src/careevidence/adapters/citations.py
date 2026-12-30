"""Where the citations of a FHIR record or of a policy are checked again."""

from __future__ import annotations

from careevidence.adapters.fhir import open_hapi_reader
from careevidence.domain.errors import NotFoundError
from careevidence.domain.evidence import CitedSource, FhirLocator, PolicyLocator
from careevidence.domain.fhir import FhirScope
from careevidence.domain.policy import requirement_sha256
from careevidence.ingestion.policies import PolicyRegistry


class HapiCitations:
    """Implements ``RecordCitationPort`` over a FHIR server, with one connection for each read."""

    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def read_cited(self, scope: FhirScope, locator: FhirLocator) -> CitedSource:
        with open_hapi_reader(self._base_url) as reader:
            return reader.read_cited(scope, locator)


class RegistryCitations:
    """Implements ``PolicyCitationPort``. A section is one requirement of a revision."""

    def __init__(self, registry: PolicyRegistry) -> None:
        self._registry = registry

    def read_cited(self, locator: PolicyLocator) -> CitedSource:
        family = self._registry.get(locator.policy_id)
        for revision in family.revisions:
            if (revision.revision, revision.effective_from) != (
                locator.revision,
                locator.effective_from,
            ):
                continue
            for requirement in revision.requirements:
                if requirement.requirement_id == locator.section:
                    return CitedSource(
                        sha256=requirement_sha256(family.policy_id, revision, requirement),
                        quote=requirement.description,
                        title=family.title,
                        effective_at=revision.effective_from,
                    )
        raise NotFoundError
