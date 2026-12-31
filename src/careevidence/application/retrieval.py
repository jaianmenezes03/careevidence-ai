"""Read recorded searches of the patients assigned to the caller. Nothing runs here."""

from __future__ import annotations

from collections.abc import Callable

from careevidence.application.audit import AuditedReader, audit_reference
from careevidence.domain.audit import AuditAction
from careevidence.domain.entities import ActorContext
from careevidence.domain.errors import NotFoundError, UpstreamDataError, ValidationError
from careevidence.retrieval.recorded import RecordedResult

_UNKNOWN = "unknown_result"

type LoadResults = Callable[[], tuple[RecordedResult, ...]]


class ListRecordedRetrievalUseCase:
    """Return the results whose case the caller may choose, without an audit event.

    Like the list of cases, it gives IDs and the text of the queries, and no quote.
    """

    def __init__(self, load: LoadResults) -> None:
        self._load = load

    def execute(self, actor: ActorContext) -> tuple[RecordedResult, ...]:
        return tuple(r for r in _results(self._load) if _is_visible(actor, r))


class ReadRecordedRetrievalUseCase:
    """Return one result. A hidden one gives the same answer as one that was never recorded."""

    def __init__(self, load: LoadResults, reader: AuditedReader) -> None:
        self._load = load
        self._reader = reader

    def execute(
        self, actor: ActorContext, case_id: str, query_id: str, variant: str
    ) -> RecordedResult:
        key = (case_id, query_id, variant)
        found = next((r for r in _results(self._load) if r.key == key), None)

        def read() -> RecordedResult:
            if found is None or not _is_visible(actor, found):
                raise NotFoundError
            return found

        # Unknown IDs are text from the caller, so they stay out of the audit.
        resource = _UNKNOWN if found is None else audit_reference(*key)
        return self._reader.read(actor, AuditAction.READ_RETRIEVAL, resource, read)


def _is_visible(actor: ActorContext, result: RecordedResult) -> bool:
    return actor.can_access_patient(result.tenant_id, result.patient_id)


def _results(load: LoadResults) -> tuple[RecordedResult, ...]:
    try:
        return load()
    except ValidationError as error:
        raise UpstreamDataError("A recorded result failed its check.") from error
