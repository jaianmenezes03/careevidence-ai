"""Recorded searches: strict files, one owner each, and nothing invented when there are none."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from careevidence.adapters.config import Settings
from careevidence.domain.errors import ValidationError
from careevidence.retrieval.manifest import load_manifest
from careevidence.retrieval.recorded import load_recorded_results
from tests.contract.evidence_support import PATIENT, EvidenceApi, headers, open_api

pytestmark = pytest.mark.contract

VARIANTS = Path("config/retrieval")
URL = "/v1/sandbox/retrieval"
QUOTE = "Invented passage for the test"


def _result(variant: str = "r0-bm25", **changes: Any) -> dict[str, Any]:
    """An invented ranking with the shape of a recorded one. It measures nothing."""
    manifest = load_manifest(VARIANTS / f"{variant}.json")
    passage = {"source_id": "doc_1", "source_title": None, "source_version": "1", "quote": QUOTE}
    return {
        "schema_version": 1,
        "tenant_id": "tenant_alpha",
        "patient_id": PATIENT,
        "inputs": {
            "case_id": "case_1",
            "query_id": "query_1",
            "query_text": "signed referral",
            "as_of": "2026-05-10T00:00:00Z",
            "backend": manifest.index.engine,
            "index_version": "index_1",
            "splitter_version": manifest.splitter_version,
            "filter_version": manifest.filter_version,
            "pool_limit": manifest.pool_limit,
        },
        "variant": variant,
        "config_sha256": manifest.sha256(),
        "legs": [leg.value for leg in manifest.legs],
        "reranker_id": None,
        "score_method": "rrf",
        "candidates": [
            {"chunk_id": "chunk_1", "rank": 1, "score": 0.5, **passage},
            {"chunk_id": "chunk_2", "rank": 2, "score": None, **passage},
        ],
    } | changes


def _write(directory: Path, *results: dict[str, Any]) -> Path:
    folder = directory / "results"
    folder.mkdir()
    for number, result in enumerate(results):
        (folder / f"{number}.json").write_text(json.dumps(result), encoding="utf-8")
    return folder


@pytest.fixture
def open_with(tmp_path: Path) -> Any:
    opened: list[EvidenceApi] = []

    def build(*results: dict[str, Any]) -> EvidenceApi:
        settings = Settings(retrieval_results=_write(tmp_path, *results))
        opened.append(open_api(tmp_path, settings=settings))
        return opened[0]

    yield build
    for api in opened:
        api.engine.dispose()


def _read(api: EvidenceApi, identity: dict[str, str] | None = None, **ids: str) -> httpx.Response:
    query = {"case_id": "case_1", "query_id": "query_1", "variant": "r0-bm25"} | ids
    return api.client.get(f"{URL}/result", params=query, headers=identity or headers())


def test_the_committed_results_are_valid() -> None:
    settings = Settings()
    load_recorded_results(settings.retrieval_results, settings.retrieval_variants)


def test_without_a_recorded_run_there_is_nothing_to_choose(open_with: Any) -> None:
    api = open_with()
    response = api.client.get(URL, headers=headers())
    assert (response.status_code, response.json()) == (200, {"cases": [], "variants": []})
    assert _read(api).status_code == 404


def test_the_choices_are_only_what_was_recorded(open_with: Any) -> None:
    second = _result()
    second["inputs"] = second["inputs"] | {"query_id": "query_0", "query_text": "other"}
    api = open_with(_result(), _result("r2-hybrid"), second)
    response = api.client.get(URL, headers=headers())
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {
        "cases": [
            {
                "case_id": "case_1",
                "queries": [
                    {"query_id": "query_0", "text": "other"},
                    {"query_id": "query_1", "text": "signed referral"},
                ],
            }
        ],
        "variants": [{"name": "r0-bm25"}, {"name": "r2-hybrid"}],
    }


def test_a_result_is_served_as_recorded_without_its_owner(open_with: Any) -> None:
    recorded = _result()
    api = open_with(recorded)
    response = _read(api)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    hidden = ("schema_version", "tenant_id", "patient_id")
    assert response.json() == {k: v for k, v in recorded.items() if k not in hidden}
    name = "case_1/query_1/r0-bm25"
    assert api.audit() == [("tenant_alpha", "retrieval_result.read", name, "allowed")]


@pytest.mark.security
@pytest.mark.parametrize(
    "identity",
    [headers(tenant="tenant_beta"), headers("patient_syn_01"), headers("")],
    ids=["tenant", "patient", "empty"],
)
def test_a_result_of_someone_else_is_like_a_missing_one(
    open_with: Any, identity: dict[str, str]
) -> None:
    api = open_with(_result())
    denied, absent = _read(api, identity), _read(api, case_id="Danette Kris")
    assert (denied.status_code, denied.content) == (404, absent.content)
    assert api.client.get(URL, headers=identity).json() == {"cases": [], "variants": []}
    assert [row[2:] for row in api.audit()] == [
        ("case_1/query_1/r0-bm25", "denied"),
        ("unknown_result", "denied"),
    ]


@pytest.mark.security
def test_both_reads_need_an_identity(open_with: Any) -> None:
    api = open_with(_result())
    assert api.client.get(URL).status_code == 401
    assert api.client.get(f"{URL}/result", params={}).status_code in {401, 422}


def test_a_broken_file_stops_only_the_laboratory(open_with: Any) -> None:
    api = open_with(_result(config_sha256="0" * 64))
    assert api.client.get(URL, headers=headers()).status_code == 502
    response = _read(api)
    assert response.status_code == 502
    assert QUOTE not in response.text
    assert api.client.get(api.evidence_url, headers=headers()).status_code == 200


def _edit(change: Callable[[dict[str, Any]], object]) -> dict[str, Any]:
    result = _result()
    change(result)
    return result


@pytest.mark.parametrize(
    "result",
    [
        _result(config_sha256="0" * 64),
        _edit(lambda r: r.update(variant="r9")),
        _result(legs=["dense"]),
        _result(reranker_id="model"),
        _result(score_method="reranker"),
        _result(extra=1),
        _edit(lambda r: r["inputs"].update(pool_limit=1)),
        _edit(lambda r: r["inputs"].update(splitter_version="other")),
        _edit(lambda r: r["inputs"].update(as_of="2026-05-10T00:00:00")),
        _edit(lambda r: r["candidates"][1].update(rank=3)),
        _edit(lambda r: r["candidates"][1].update(chunk_id="chunk_1")),
        _edit(lambda r: r["candidates"][0].update(score="0.5")),
        _edit(lambda r: r["candidates"].extend({**r["candidates"][0]} for _ in range(60))),
    ],
    ids=[
        "edited variant",
        "unknown variant",
        "legs",
        "reranker",
        "score method",
        "unknown field",
        "pool limit",
        "splitter",
        "no time zone",
        "rank gap",
        "repeated passage",
        "text score",
        "too many",
    ],
)
def test_an_untrusted_file_is_refused(tmp_path: Path, result: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        load_recorded_results(_write(tmp_path, result), VARIANTS)


@pytest.mark.parametrize(
    "second",
    [
        _result(),
        _result("r2-hybrid", patient_id="patient_syn_01"),
        _result("r2-hybrid") | {"inputs": _result("r2-hybrid")["inputs"] | {"query_text": "x"}},
    ],
    ids=["twice", "two owners", "two texts"],
)
def test_files_that_disagree_are_refused(tmp_path: Path, second: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        load_recorded_results(_write(tmp_path, _result(), second), VARIANTS)


@pytest.mark.security
def test_the_text_of_a_result_stays_out_of_its_repr(tmp_path: Path) -> None:
    (result,) = load_recorded_results(_write(tmp_path, _result()), VARIANTS)
    assert QUOTE not in repr(result)
    assert "signed referral" not in repr(result)


def test_a_repeated_key_is_refused(tmp_path: Path) -> None:
    folder = _write(tmp_path)
    text = json.dumps(_result()).replace('{"schema_version"', '{"variant": "x", "schema_version"')
    (folder / "0.json").write_text(text, encoding="utf-8")
    with pytest.raises(ValidationError):
        load_recorded_results(folder, VARIANTS)
