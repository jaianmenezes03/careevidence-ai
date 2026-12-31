"""Find a stored record for a caller when its address does not name the patient."""

from __future__ import annotations

from collections.abc import Callable, Iterator

from careevidence.domain.documents import CITABLE_STATES, DocumentVersion
from careevidence.domain.entities import ActorContext
from careevidence.domain.errors import NotFoundError, UpstreamDataError, ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ports import DocumentRepository
from careevidence.domain.validation import require_domain_id


def first_visible[T](actor: ActorContext, read: Callable[[FhirScope], T]) -> T:
    """Try each assigned patient, because the address of a citation does not name one."""
    for scope in _scopes(actor):
        try:
            return read(scope)
        except NotFoundError:
            continue
        except (ValidationError, ValueError) as error:
            # The IDs were checked before, so the stored record is what cannot be read.
            raise UpstreamDataError from error
    raise NotFoundError


def readable_version(
    repository: DocumentRepository, scope: FhirScope, document_id: str, version_id: str
) -> DocumentVersion:
    """A withdrawn document stays readable, because older citations must still resolve."""
    if repository.get_state(scope, document_id, version_id) not in CITABLE_STATES:
        raise NotFoundError
    return repository.get_version(scope, document_id, version_id)


def is_domain_id(value: str) -> bool:
    try:
        require_domain_id(value)
    except ValidationError:
        return False
    return True


def _scopes(actor: ActorContext) -> Iterator[FhirScope]:
    if is_domain_id(actor.tenant_id):
        for patient_id in sorted(filter(is_domain_id, actor.assigned_patient_ids)):
            yield FhirScope.for_actor(actor, patient_id)
