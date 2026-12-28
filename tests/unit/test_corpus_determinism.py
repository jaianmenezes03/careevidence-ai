"""H1 corpus: size, determinism, references, versions and planted retrieval traps."""

from __future__ import annotations

import base64
import copy
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirReference, from_fhir_id
from careevidence.ingestion.corpus import (
    Corpus,
    build_corpus,
    load_corpus_inputs,
    render_corpus,
)
from careevidence.ingestion.fhir_builder import DOMAIN_ID_SYSTEM, RECORDED_AT_URL, TENANT_SYSTEM
from careevidence.ingestion.files import check_files, write_files
from careevidence.ingestion.fixtures import generate_h0_fixture
from careevidence.ingestion.scenarios import SCENARIOS

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
FIXTURE_DIR = DATA_DIR / "fixtures" / "h1" / "fhir"


@pytest.fixture(scope="module")
def corpus() -> Corpus:
    return build_corpus(load_corpus_inputs(DATA_DIR))


def _all(corpus: Corpus, resource_type: str) -> list[dict[str, Any]]:
    return [r for b in corpus.bundles for r in b.resources if r["resourceType"] == resource_type]


def _logical(resources: list[dict[str, Any]]) -> set[str]:
    return {r["id"] for r in resources}


def _recorded_at(resource: dict[str, Any]) -> str:
    values = [e["valueInstant"] for e in resource["extension"] if e["url"] == RECORDED_AT_URL]
    assert len(values) == 1
    return str(values[0])


def _text(document: dict[str, Any]) -> str:
    return base64.b64decode(document["content"][0]["attachment"]["data"]).decode("utf-8")


@pytest.mark.unit
def test_corpus_size(corpus: Corpus) -> None:
    patients = [b for b in corpus.bundles if b.patient_id is not None]
    assert Counter(b.tenant_id for b in patients) == {"tenant_alpha": 6, "tenant_beta": 6}
    requests = _all(corpus, "ServiceRequest")
    assert len(_logical(requests)) == 24
    assert set(Counter(r["subject"]["reference"] for r in requests).values()) == {2}
    assert 55 <= len(_logical(_all(corpus, "DocumentReference"))) <= 65
    for resource_type in ("Coverage", "Questionnaire", "QuestionnaireResponse", "Practitioner"):
        assert _all(corpus, resource_type)


@pytest.mark.unit
def test_rebuild_matches_committed_files(corpus: Corpus) -> None:
    inputs = load_corpus_inputs(DATA_DIR)
    before = copy.deepcopy(inputs.seed)
    rebuilt = build_corpus(inputs)
    assert inputs.seed == before
    assert rebuilt.sha256 == corpus.sha256
    committed = {
        p.relative_to(FIXTURE_DIR).as_posix(): p.read_bytes() for p in FIXTURE_DIR.rglob("*.json")
    }
    assert render_corpus(rebuilt) == committed


@pytest.mark.unit
def test_h0_fixture_checksum_unchanged() -> None:
    assert generate_h0_fixture().sha256 == (
        "ffb640f034706aa7ca3ff3db9f10fa391db19b66a9be6977902983d010a07623"
    )


@pytest.mark.unit
def test_write_and_drift_detection(corpus: Corpus, tmp_path: Path) -> None:
    rendered = render_corpus(corpus)
    write_files(rendered, tmp_path)
    check_files(rendered, tmp_path)
    target = next(tmp_path.rglob("patient_syn_01.json"))
    original = target.read_bytes()
    target.write_bytes(original + b" ")
    with pytest.raises(ValidationError, match="patient_syn_01"):
        check_files(rendered, tmp_path)
    target.write_bytes(original)
    (tmp_path / "extra.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValidationError, match="extra"):
        check_files(rendered, tmp_path)
    with pytest.raises(ValidationError, match="extra"):
        write_files(rendered, tmp_path)


def _references(value: Any) -> list[str]:
    if isinstance(value, dict):
        found = [value["reference"]] if isinstance(value.get("reference"), str) else []
        return found + [r for v in value.values() for r in _references(v)]
    if isinstance(value, list):
        return [r for v in value for r in _references(v)]
    return []


@pytest.mark.security
def test_references_stay_inside_patient_or_tenant_shared_bundle(corpus: Corpus) -> None:
    ids = {
        (b.tenant_id, b.patient_id): {f"{r['resourceType']}/{r['id']}" for r in b.resources}
        for b in corpus.bundles
    }
    owned = [i for group in ids.values() for i in group]
    assert len(owned) == len(set(owned))
    for bundle in corpus.bundles:
        reachable = ids[(bundle.tenant_id, bundle.patient_id)] | ids[(bundle.tenant_id, None)]
        for resource in bundle.resources:
            tags = [t["code"] for t in resource["meta"]["tag"] if t["system"] == TENANT_SYSTEM]
            assert tags == [bundle.tenant_id]
            for reference in _references(resource):
                FhirReference.parse(reference)
                assert reference in reachable


@pytest.mark.unit
def test_domain_identifier_matches_fhir_id(corpus: Corpus) -> None:
    for bundle in corpus.bundles:
        for resource in bundle.resources:
            raw = resource["identifier"]
            identifiers = raw if isinstance(raw, list) else [raw]
            assert identifiers == [
                {"system": DOMAIN_ID_SYSTEM, "value": from_fhir_id(resource["id"])}
            ]


@pytest.mark.unit
def test_versions_are_contiguous_and_recorded_in_order(corpus: Corpus) -> None:
    versions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for bundle in corpus.bundles:
        for resource in bundle.resources:
            versions[f"{resource['resourceType']}/{resource['id']}"].append(resource)
    for history in versions.values():
        numbers = [r["meta"]["versionId"] for r in history]
        assert numbers == [str(n) for n in range(1, len(history) + 1)]
        times = [_recorded_at(r) for r in history]
        assert times == sorted(set(times))
    assert sum(len(history) > 1 for history in versions.values()) >= 3


@pytest.mark.unit
def test_planted_traps_exist(corpus: Corpus) -> None:
    names = defaultdict(set)
    for bundle in corpus.bundles:
        for r in bundle.resources:
            if r["resourceType"] == "Patient":
                names[json.dumps(r["name"])].add((bundle.tenant_id, bundle.patient_id))
    homonyms = [owners for owners in names.values() if len(owners) > 1]
    assert {len({tenant for tenant, _ in owners}) for owners in homonyms} == {1, 2}

    texts = defaultdict(set)
    for bundle in corpus.bundles:
        for r in bundle.resources:
            if r["resourceType"] == "DocumentReference":
                texts[_text(r)].add((bundle.tenant_id, bundle.patient_id, r["id"]))
    shared = [owners for owners in texts.values() if len(owners) > 1]
    assert any(len({o[0] for o in owners}) == 2 for owners in shared)
    assert any(len({o[1] for o in owners}) == 1 for owners in shared)

    documents = _all(corpus, "DocumentReference")
    assert any(d["status"] == "superseded" for d in documents)
    assert any("relatesTo" in d for d in documents)


@pytest.mark.security
def test_scenario_labels_never_reach_the_corpus(corpus: Corpus) -> None:
    content = "".join(
        json.dumps(r) + (_text(r) if r["resourceType"] == "DocumentReference" else "")
        for b in corpus.bundles
        for r in b.resources
    )
    tags = {tag for scenario in SCENARIOS for tag in scenario.slice_tags}
    assert tags
    for marker in (*tags, "style_", "template_family", "fictional-policy", "slice"):
        assert marker not in content
