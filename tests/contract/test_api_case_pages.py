"""Pages of the inbox: every case once, in the asked order, inside the scope of the caller."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from careevidence.adapters.config import Settings
from careevidence.adapters.memory import InMemoryCaseRepository, InMemoryRunRepository
from careevidence.api.app import create_app
from careevidence.application.worklist import ListWorklistUseCase, Order, SortField, WorklistQuery
from careevidence.domain.entities import ActorContext, Role, SyntheticCase
from tests.contract.evidence_support import headers
from tests.contract.test_api_worklist import ALPHA, CASE, T0

pytestmark = pytest.mark.contract


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(Settings()))


def _get(client: TestClient, identity: dict[str, str] = ALPHA, **query: Any) -> dict[str, Any]:
    response = client.get("/v1/cases", params=query, headers=identity)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _walk(client: TestClient, **query: Any) -> list[dict[str, Any]]:
    pages = [_get(client, **query)]
    while pages[-1]["next_after"] is not None:
        assert len(pages) < 20
        pages.append(_get(client, after=pages[-1]["next_after"], **query))
    return pages


@pytest.mark.parametrize("sort", ["updated_at", "created_at"])
@pytest.mark.parametrize("order", ["asc", "desc"])
@pytest.mark.parametrize("limit", [1, 5, 12])
def test_the_pages_give_every_case_once_in_order(
    client: TestClient, sort: str, order: str, limit: int
) -> None:
    pages = _walk(client, sort=sort, order=order, limit=limit)
    items = [item for page in pages for item in page["items"]]
    assert len({item["case_id"] for item in items}) == len(items) == 12
    dates = [item[sort] for item in items]
    assert dates == sorted(dates, reverse=order == "desc")
    assert all(page["count"] == limit for page in pages[:-1])
    assert all(page["totals"] == pages[0]["totals"] for page in pages)
    assert len(pages) == -(-12 // limit)


def test_the_filters_stay_on_every_page(client: TestClient) -> None:
    pages = _walk(client, policy_family="fictional-policy-imaging", queue="needs_run", limit=1)
    found = [item for page in pages for item in page["items"]]
    assert {item["policy_family"] for item in found} == {"fictional-policy-imaging"}
    assert len(found) == pages[0]["totals"]["needs_run"] > 1


@pytest.mark.parametrize("descending", [True, False])
def test_cases_with_the_same_date_are_neither_lost_nor_repeated(descending: bool) -> None:
    names = [f"case_{number}" for number in range(7)]
    cases = [
        SyntheticCase(name, "tenant_alpha", "patient_1", "req_1", CASE.policy_family, T0)
        for name in reversed(names)
    ]
    use_case = ListWorklistUseCase(InMemoryCaseRepository(cases), InMemoryRunRepository())
    actor = ActorContext(
        "actor_1", "tenant_alpha", frozenset({Role.REVIEWER}), frozenset({"patient_1"})
    )
    order = Order(SortField.CREATED_AT, descending)
    page = use_case.execute(actor, WorklistQuery(order=order, limit=3))
    seen = [item.case.case_id for item in page.items]
    while page.next_after is not None:
        query = WorklistQuery(order=order, limit=3, after=page.next_after)
        page = use_case.execute(actor, query)
        seen += [item.case.case_id for item in page.items]
    assert seen == names


def test_a_run_started_between_two_pages_does_not_move_a_case_by_created_at(
    client: TestClient,
) -> None:
    query = {"sort": "created_at", "limit": 6}
    first = _get(client, **query)
    moved = _get(client, after=first["next_after"], **query)["items"][0]["case_id"]
    body = {"policy_id": "p", "as_of": "2026-08-01T00:00:00Z", "configuration_id": "c"}
    keyed = {**ALPHA, "Idempotency-Key": "k"}
    assert client.post(f"/v1/cases/{moved}/runs", json=body, headers=keyed).status_code == 202
    second = _get(client, after=first["next_after"], **query)
    ids = [item["case_id"] for page in (first, second) for item in page["items"]]
    assert len(set(ids)) == len(ids) == 12


def _cursor(*parts: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(parts).encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "cursor",
    [
        "x",
        "é",
        "!!!!",
        _cursor("created_at", True, "2026-01-01T00:00:00+00:00", "case_1"),
        _cursor("updated_at", False, "2026-01-01T00:00:00+00:00", "case_1"),
        _cursor("updated_at", True, "2026-01-01T00:00:00", "case_1"),
        _cursor("updated_at", True, "yesterday", "case_1"),
        _cursor("updated_at", True, 5, "case_1"),
        _cursor("updated_at", True, "2026-01-01T00:00:00+00:00", 5),
        _cursor("updated_at", True),
        base64.urlsafe_b64encode(b"5").decode(),
    ],
)
def test_a_cursor_that_does_not_fit_is_refused(client: TestClient, cursor: str) -> None:
    response = client.get("/v1/cases", params={"after": cursor}, headers=ALPHA)
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"


@pytest.mark.parametrize("query", [{"limit": 0}, {"limit": 201}, {"sort": "x"}, {"order": "x"}])
def test_the_page_is_bounded(client: TestClient, query: dict[str, Any]) -> None:
    assert client.get("/v1/cases", params=query, headers=ALPHA).status_code == 422


@pytest.mark.security
def test_a_cursor_of_someone_else_gives_nothing_more(client: TestClient) -> None:
    cursor = _get(client, limit=1)["next_after"]
    beta = headers("patient_syn_07,patient_syn_02", tenant="tenant_beta")
    everything = _get(client, beta)
    assert {item["patient_id"] for item in everything["items"]} == {"patient_syn_07"}
    rest = _get(client, beta, after=cursor)
    assert {item["patient_id"] for item in rest["items"]} <= {"patient_syn_07"}
