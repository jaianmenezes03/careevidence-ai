"""The cases of the H1 corpus: one for each service request.

They come only from the FHIR records. The oracle and the splits hold the expected answers, so
nothing here reads them.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from careevidence.domain.entities import SyntheticCase
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import from_fhir_id
from careevidence.domain.validation import require
from careevidence.ingestion.corpus import load_corpus, service_family_of
from careevidence.ingestion.synthea import Resource

_REQUEST_PREFIX = "req_syn_"


def load_corpus_cases(directory: Path) -> tuple[SyntheticCase, ...]:
    """Return every case in ID order, or fail when a request cannot become one."""
    cases: dict[str, SyntheticCase] = {}
    for bundle in load_corpus(directory).bundles:
        documents = _count_documents(bundle.resources)
        for resource in bundle.resources:
            if resource["resourceType"] != "ServiceRequest":
                continue
            case = _to_case(bundle.tenant_id, bundle.patient_id, resource, documents)
            require(case.case_id not in cases, "Two requests give the same case.")
            cases[case.case_id] = case
    require(bool(cases), "The corpus has no service request.")
    return tuple(cases[case_id] for case_id in sorted(cases))


def _count_documents(resources: Iterable[Resource]) -> int:
    """Count each document once, whatever its number of versions."""
    return len({r["id"] for r in resources if r["resourceType"] == "DocumentReference"})


def _to_case(
    tenant_id: str, patient_id: str | None, request: Resource, documents: int
) -> SyntheticCase:
    try:
        request_id = from_fhir_id(request["id"])
        subject = from_fhir_id(request["subject"]["reference"].removeprefix("Patient/"))
        service = request["code"]["coding"][0]
        code, title = service["code"], str(service["display"]).strip()
        authored = datetime.fromisoformat(request["authoredOn"])
    except (IndexError, KeyError, TypeError, ValueError) as error:
        raise ValidationError("A service request of the corpus is incomplete.") from error
    require(request_id.startswith(_REQUEST_PREFIX), "Unexpected service request ID.")
    require(bool(title), "A service request of the corpus has no title.")
    if subject != patient_id:
        raise ValidationError("A service request is stored with another patient.")
    return SyntheticCase(
        case_id=f"case_syn_{request_id.removeprefix(_REQUEST_PREFIX)}",
        tenant_id=tenant_id,
        patient_id=subject,
        service_request_ref=request_id,
        policy_family=f"fictional-policy-{service_family_of(code)}",
        created_at=authored,
        document_count=documents,
        request_title=title,
    )
