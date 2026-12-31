"""What a person may choose when starting a run (GAP-15)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from careevidence.adapters.config import Settings
from careevidence.adapters.memory import InMemoryCaseRepository
from careevidence.api.app import create_app
from careevidence.application.cases import GetCaseUseCase
from careevidence.application.run_options import RUN_CONFIGURATIONS, ReadRunOptionsUseCase
from careevidence.domain.entities import ActorContext, Role, SyntheticCase
from careevidence.domain.errors import UpstreamDataError
from careevidence.ingestion.policies import load_policy_registry
from tests.contract.evidence_support import headers

pytestmark = pytest.mark.contract

ALPHA = headers(",".join(f"patient_syn_{n:02d}" for n in range(1, 7)))
POLICIES = load_policy_registry(Path(__file__).parents[2] / "data" / "policies")
ACTOR = ActorContext(
    "actor_1", "tenant_alpha", frozenset({Role.REVIEWER}), frozenset({"patient_1"})
)


class _At:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now_utc(self) -> datetime:
        return self._now


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(Settings()))


def _use_case(now: datetime, policy: str = "fictional-policy-device") -> ReadRunOptionsUseCase:
    case = SyntheticCase("case_1", "tenant_alpha", "patient_1", "req_1", policy, now)
    return ReadRunOptionsUseCase(
        GetCaseUseCase(InMemoryCaseRepository([case])), POLICIES.get, _At(now)
    )


def test_every_case_offers_its_own_policy_and_a_run_accepts_the_options(
    client: TestClient,
) -> None:
    cases = client.get("/v1/cases", headers=ALPHA).json()["items"]
    assert len({case["policy_family"] for case in cases}) == 3
    for case in cases:
        url = f"/v1/cases/{case['case_id']}"
        before = datetime.now(UTC)
        response = client.get(f"{url}/run-options", headers=ALPHA)
        assert response.status_code == 200
        body = response.json()
        assert body["case_id"] == case["case_id"]
        assert before <= datetime.fromisoformat(body["as_of"]) <= datetime.now(UTC)
        (policy,) = body["policies"]
        assert policy["policy_id"] == case["policy_family"]
        assert policy["title"] == POLICIES.get(case["policy_family"]).title
        assert body["configurations"] == list(RUN_CONFIGURATIONS)
        chosen = {
            "policy_id": policy["policy_id"],
            "as_of": body["as_of"],
            "configuration_id": body["configurations"][0],
        }
        started = client.post(
            f"{url}/runs", json=chosen, headers={**ALPHA, "Idempotency-Key": "options-1"}
        )
        assert started.status_code == 202
        assert {name: started.json()[name] for name in chosen} == chosen


@pytest.mark.parametrize(
    ("now", "revision"),
    [
        (datetime(2025, 6, 30, tzinfo=UTC), None),
        (datetime(2026, 4, 30, tzinfo=UTC), "v1"),
        (datetime(2026, 5, 1, tzinfo=UTC), "v2"),
    ],
)
def test_the_revision_is_the_one_in_force_now(now: datetime, revision: str | None) -> None:
    options = _use_case(now).execute(ACTOR, "case_1")
    assert (options.as_of, options.policies[0].revision) == (now, revision)


def test_a_case_without_its_policy_is_a_fault_of_the_source() -> None:
    with pytest.raises(UpstreamDataError):
        _use_case(datetime(2026, 5, 1, tzinfo=UTC), "fictional-policy-gone").execute(
            ACTOR, "case_1"
        )


@pytest.mark.security
@pytest.mark.parametrize(
    "who", [headers("patient_syn_02"), {**ALPHA, "X-Dev-Tenant-Id": "tenant_beta"}]
)
def test_a_hidden_case_is_like_one_that_does_not_exist(
    client: TestClient, who: dict[str, str]
) -> None:
    items = client.get("/v1/cases", headers=headers("patient_syn_01")).json()["items"]
    case_id = items[0]["case_id"]
    who = {**who, "X-Request-ID": "req_fixed"}
    hidden = client.get(f"/v1/cases/{case_id}/run-options", headers=who)
    missing = client.get("/v1/cases/case_missing/run-options", headers=who)
    assert hidden.status_code == missing.status_code == 404
    assert hidden.text.replace(case_id, "case_missing") == missing.text
    assert client.get(f"/v1/cases/{case_id}/run-options").status_code == 401
