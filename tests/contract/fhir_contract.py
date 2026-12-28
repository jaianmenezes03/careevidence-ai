"""Behavior every FHIR reader must have, whatever the source behind it.

Subclass ``FhirReadContract`` and provide a ``reader`` fixture loaded with the H1 corpus.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from careevidence.domain.entities import ActorContext, Role
from careevidence.domain.errors import NotFoundError, ValidationError
from careevidence.domain.fhir import (
    DocumentFilters,
    FhirReference,
    FhirScope,
    ResourceType,
    ResourceView,
    to_fhir_id,
)
from careevidence.domain.ports import FhirReadPort
from careevidence.ingestion.corpus import Corpus, load_corpus
from careevidence.ingestion.oracle import load_oracle

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "h1"
LATER = datetime(2027, 1, 1, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
AMENDED_ORDER = FhirReference(ResourceType.DOCUMENT_REFERENCE, "doc.syn.007.01")
ORDER_SIGNED_AT = datetime(2026, 5, 19, 15, tzinfo=UTC)
ORDER_FORM = "fict-doc-order"


def scope_for(patient_id: str, tenant_id: str) -> FhirScope:
    actor = ActorContext(
        actor_id="actor_contract",
        tenant_id=tenant_id,
        roles=frozenset({Role.REVIEWER}),
        assigned_patient_ids=frozenset({patient_id}),
    )
    return FhirScope.for_actor(actor, patient_id)


ALPHA_4 = scope_for("patient_syn_04", "tenant_alpha")


def attribute(view: ResourceView, name: str) -> str | None:
    return dict(view.attributes).get(name)


def ids(views: tuple[ResourceView, ...]) -> set[str]:
    return {view.pointer.reference.resource_id for view in views}


class FhirReadContract:
    """Shared contract suite. Not collected on its own."""

    @pytest.fixture(scope="class")
    def corpus(self) -> Corpus:
        return load_corpus(FIXTURE_DIR / "fhir")

    def test_current_read_returns_latest_version(self, reader: FhirReadPort) -> None:
        view = reader.read_resource(ALPHA_4, AMENDED_ORDER)
        assert view.pointer.reference.version == "2"
        assert attribute(view, "signed") == "true"
        assert view.pointer.recorded_at == ORDER_SIGNED_AT

    def test_historical_read_by_argument_or_reference(self, reader: FhirReadPort) -> None:
        by_argument = reader.read_resource(ALPHA_4, AMENDED_ORDER, "1")
        versioned = FhirReference.parse(f"{AMENDED_ORDER}/_history/1")
        assert reader.read_resource(ALPHA_4, versioned) == by_argument
        assert attribute(by_argument, "signed") == "false"
        current = reader.read_resource(ALPHA_4, AMENDED_ORDER)
        assert by_argument.pointer.content_sha256 != current.pointer.content_sha256
        with pytest.raises(ValidationError):
            reader.read_resource(ALPHA_4, versioned, "2")

    def test_missing_and_denied_reads_are_indistinguishable(self, reader: FhirReadPort) -> None:
        attempts = [
            (ALPHA_4, "DocumentReference/doc.absent", None),
            (ALPHA_4, str(AMENDED_ORDER), "99"),
            (ALPHA_4, "Patient/patient.syn.05", None),
            (ALPHA_4, "Patient/patient.syn.10", None),
            (ALPHA_4, "Organization/org.beta.clinic", None),
            (scope_for("patient_syn_05", "tenant_alpha"), str(AMENDED_ORDER), None),
            (scope_for("patient_syn_04", "tenant_beta"), str(AMENDED_ORDER), None),
            (scope_for("patient_syn_04", "tenant_beta"), str(AMENDED_ORDER), "1"),
        ]
        errors = set()
        for scope, reference, version in attempts:
            with pytest.raises(NotFoundError) as caught:
                reader.read_resource(scope, FhirReference.parse(reference), version)
            errors.add((caught.value.code, caught.value.message))
        assert len(errors) == 1

    def test_no_foreign_resource_is_readable(self, reader: FhirReadPort, corpus: Corpus) -> None:
        foreign = {
            f"{r['resourceType']}/{r['id']}"
            for b in corpus.bundles
            for r in b.resources
            if b.patient_id != ALPHA_4.patient_id
            and not (b.patient_id is None and b.tenant_id == ALPHA_4.tenant_id)
        }
        assert len(foreign) > 200
        for reference in foreign:
            with pytest.raises(NotFoundError):
                reader.read_resource(ALPHA_4, FhirReference.parse(reference))

    def test_tenant_shared_resource_is_readable(self, reader: FhirReadPort) -> None:
        view = reader.read_resource(ALPHA_4, FhirReference.parse("Organization/org.alpha.clinic"))
        assert attribute(view, "name") == "Fictional Clinic Alpha"

    def test_context_is_point_in_time(self, reader: FhirReadPort) -> None:
        def order_version(as_of: datetime) -> str | None:
            context = reader.get_patient_context(ALPHA_4, "req_syn_007", as_of)
            document = next(
                d
                for d in context.documents
                if d.pointer.reference.resource_id == AMENDED_ORDER.resource_id
            )
            return document.pointer.reference.version

        assert order_version(ORDER_SIGNED_AT - MINUTE) == "1"
        assert order_version(ORDER_SIGNED_AT) == "2"

    def test_context_hides_the_future_and_other_requests(self, reader: FhirReadPort) -> None:
        as_of = datetime(2026, 5, 20, 14, tzinfo=UTC)
        context = reader.get_patient_context(ALPHA_4, "req_syn_007", as_of)
        assert context.request.pointer.reference.resource_id == "req.syn.007"
        views = (context.request, *context.resources, *context.documents)
        for view in views:
            assert view.pointer.recorded_at <= as_of
            assert view.pointer.effective_at is None or view.pointer.effective_at <= as_of
        types = {v.pointer.reference.resource_type for v in context.resources}
        assert {ResourceType.PATIENT, ResourceType.COVERAGE, ResourceType.ENCOUNTER} <= types
        assert ResourceType.DOCUMENT_REFERENCE not in types
        assert ResourceType.SERVICE_REQUEST not in types
        assert len(ids(views)) == len(views)

    def test_context_for_unknown_foreign_or_future_request(self, reader: FhirReadPort) -> None:
        requested_at = datetime(2026, 5, 18, 14, tzinfo=UTC)
        for request_id, as_of in (
            ("req_syn_999", LATER),
            ("req_syn_001", LATER),
            ("req_syn_019", LATER),
            ("req_syn_007", requested_at - MINUTE),
        ):
            with pytest.raises(NotFoundError):
                reader.get_patient_context(ALPHA_4, request_id, as_of)
        reader.get_patient_context(ALPHA_4, "req_syn_007", requested_at)

    @pytest.mark.parametrize("request_id", ["", "../Patient/x", "req.syn.007", "x?_id=1"])
    def test_malformed_request_id_rejected(self, reader: FhirReadPort, request_id: str) -> None:
        with pytest.raises(ValidationError):
            reader.get_patient_context(ALPHA_4, request_id, LATER)

    def test_naive_time_rejected(self, reader: FhirReadPort) -> None:
        with pytest.raises(ValidationError):
            reader.get_patient_context(ALPHA_4, "req_syn_007", datetime(2026, 6, 1))

    def test_documents_filtered_by_type_encounter_and_time(self, reader: FhirReadPort) -> None:
        def listed(
            as_of: datetime = LATER,
            document_type: str | None = None,
            encounter: FhirReference | None = None,
        ) -> set[str]:
            filters = DocumentFilters(as_of, document_type, encounter)
            return ids(reader.list_documents(ALPHA_4, ALPHA_4.patient_id, filters))

        assert listed(as_of=LATER, document_type=ORDER_FORM) == {
            "doc.syn.007.01",
            "doc.syn.008.01",
        }
        # The second order was written on 2026-07-06 and only recorded nine days later.
        assert listed(as_of=datetime(2026, 7, 8, 14, tzinfo=UTC), document_type=ORDER_FORM) == {
            "doc.syn.007.01"
        }
        encounter = FhirReference.parse("Encounter/enc.req.008")
        assert listed(as_of=LATER, encounter=encounter) == {"doc.syn.008.01"}
        assert listed(as_of=LATER, document_type="unknown") == set()

    def test_documents_of_another_patient_denied(self, reader: FhirReadPort) -> None:
        for patient_id in ("patient_syn_05", "patient_syn_10", "patient_syn_99"):
            with pytest.raises(NotFoundError):
                reader.list_documents(ALPHA_4, patient_id, DocumentFilters(as_of=LATER))

    def test_superseded_document_keeps_its_status(self, reader: FhirReadPort) -> None:
        scope = scope_for("patient_syn_05", "tenant_alpha")
        documents = reader.list_documents(
            scope, scope.patient_id, DocumentFilters(as_of=LATER, document_type=ORDER_FORM)
        )
        assert [(d.pointer.reference.resource_id, d.status) for d in documents] == [
            ("doc.syn.010.01", "superseded"),
            ("doc.syn.010.02", "current"),
        ]

    def test_projection_is_minimal(self, reader: FhirReadPort) -> None:
        patient = reader.read_resource(ALPHA_4, FhirReference.parse("Patient/patient.syn.04"))
        assert {name for name, _ in patient.attributes} == {"birth_date", "gender"}
        order = reader.read_resource(ALPHA_4, AMENDED_ORDER)
        assert "Kindly process" not in str(order.attributes)
        assert "data" not in dict(order.attributes)
        assert FhirReference.parse("ServiceRequest/req.syn.007") in order.links

    def test_every_gold_locator_is_readable_only_in_scope(self, reader: FhirReadPort) -> None:
        checked = 0
        for case in load_oracle(FIXTURE_DIR / "oracle"):
            scope = scope_for(case.patient_id, case.tenant_id)
            other = "tenant_beta" if case.tenant_id == "tenant_alpha" else "tenant_alpha"
            for gold in (g for e in case.expected for g in e.gold_evidence):
                view = reader.read_resource(scope, gold.reference)
                assert view.pointer.reference == gold.reference
                assert view.pointer.recorded_at <= case.as_of
                with pytest.raises(NotFoundError):
                    reader.read_resource(scope_for(case.patient_id, other), gold.reference)
                checked += 1
        assert checked > 50

    def test_pointers_match_the_corpus(self, reader: FhirReadPort, corpus: Corpus) -> None:
        bundle = next(b for b in corpus.bundles if b.patient_id == ALPHA_4.patient_id)
        hashes = set()
        for resource in bundle.resources:
            reference = FhirReference(
                ResourceType(resource["resourceType"]),
                resource["id"],
                resource["meta"]["versionId"],
            )
            view = reader.read_resource(ALPHA_4, reference)
            assert view.pointer.reference == reference
            assert view.status == resource.get("status")
            hashes.add(view.pointer.content_sha256)
        assert len(hashes) == len(bundle.resources)
        assert to_fhir_id(ALPHA_4.patient_id) == "patient.syn.04"
