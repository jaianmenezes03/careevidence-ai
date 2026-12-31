"""The model proxy, live. The provider is simulated, so no call leaves the PC or costs money."""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from careevidence.domain.model_calls import ModelFailure, classify_failure
from tests.integration.processes import docker

COMPOSE = ("compose", "--profile", "models")
PROXY = "http://127.0.0.1:4000"
STUB = "http://127.0.0.1:4010"
STUB_INSIDE = "http://llm-stub:4010/api/v1"
# Development values from compose.yaml, valid only for the local container.
ADMIN = "sk-careevidence-admin-local-dev-only"
H5 = "sk-careevidence-h5-local-dev-only"
H6 = "sk-careevidence-h6-local-dev-only"
REFERENCE = "careevidence-reference"
PINNED = {
    "order": ["anthropic"],
    "only": ["anthropic"],
    "allow_fallbacks": False,
    "require_parameters": True,
    "data_collection": "deny",
    "max_price": {"prompt": 2, "completion": 10},
}

pytestmark = pytest.mark.integration


def ask(key: str, text: str, model: str = REFERENCE, **more: Any) -> httpx.Response:
    headers = {"Authorization": f"Bearer {key}", **more.pop("headers", {})}
    body = {"model": model, "max_tokens": 50, "messages": [{"role": "user", "content": text}]}
    return httpx.post(
        f"{PROXY}/v1/chat/completions", headers=headers, json={**body, **more}, timeout=75
    )


def admin(method: str, path: str, **more: Any) -> dict[str, Any]:
    answer = httpx.request(
        method, PROXY + path, headers={"Authorization": f"Bearer {ADMIN}"}, timeout=30, **more
    )
    assert answer.status_code == 200, answer.status_code
    body: dict[str, Any] = answer.json()
    return body


def failure_of(answer: httpx.Response) -> ModelFailure:
    return classify_failure(answer.status_code, answer.json()["error"].get("type"))


def calls() -> list[dict[str, Any]]:
    listed: list[dict[str, Any]] = httpx.get(f"{STUB}/calls").json()["calls"]
    return listed


def spend(key: str) -> float:
    return float(admin("GET", "/key/info", params={"key": key})["info"]["spend"])


def test_both_keys_have_their_own_approved_budget() -> None:
    for key, limit in ((H5, 15.0), (H6, 25.0)):
        info = admin("GET", "/key/info", params={"key": key})["info"]
        assert info["max_budget"] == limit
        assert info["budget_duration"] is None  # it never resets


class TestLocalProfile:
    def test_it_starts_alone_and_has_no_paid_route(self) -> None:
        listed = admin("GET", "/v1/model/info")["data"]
        assert [model["model_name"] for model in listed] == ["careevidence-local"]
        assert failure_of(ask(H5, "hello")) is ModelFailure.REQUEST_REJECTED

    def test_a_missing_runtime_is_an_outage(self) -> None:
        assert failure_of(ask(H5, "hello", "careevidence-local")) is ModelFailure.UNAVAILABLE


class TestReferenceProfile:
    @pytest.fixture(autouse=True)
    def _simulated(self) -> Iterator[None]:
        """Stop before the first call unless the proxy points at the simulated provider."""
        (model,) = admin("GET", "/v1/model/info")["data"]
        assert model["litellm_params"]["api_base"] == STUB_INSIDE
        httpx.delete(f"{STUB}/calls")
        yield

    def test_the_provider_is_pinned_and_the_answer_names_it(self) -> None:
        answer = ask(H5, "hello")
        assert answer.status_code == 200, answer.text
        (call,) = calls()
        assert call["path"] == "/api/v1/chat/completions"
        assert call["body"]["model"] == "anthropic/claude-sonnet-5.6"
        assert call["body"]["provider"] == PINNED
        assert "models" not in call["body"]
        body = answer.json()
        assert body["provider"] == "Anthropic"
        assert body["usage"]["cost"] == pytest.approx(0.0123)
        assert float(answer.headers["x-litellm-response-cost"]) == pytest.approx(0.0123)

    def test_an_answer_of_another_provider_is_visible(self) -> None:
        # The proxy does not refuse it. Our adapter does, with this field (ADR-011).
        assert ask(H5, "provider Other").json()["provider"] == "Other"

    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (400, ModelFailure.REQUEST_REJECTED),
            (401, ModelFailure.ACCESS_REFUSED),
            (402, ModelFailure.BUDGET_EXHAUSTED),
            (403, ModelFailure.CONTENT_BLOCKED),
            (404, ModelFailure.REQUEST_REJECTED),
            (429, ModelFailure.UNAVAILABLE),
            (500, ModelFailure.UNAVAILABLE),
            (502, ModelFailure.UNAVAILABLE),
            (503, ModelFailure.UNAVAILABLE),
        ],
    )
    def test_a_failure_is_tried_once_and_keeps_its_meaning(
        self, status: int, expected: ModelFailure
    ) -> None:
        answer = ask(H5, f"status {status}")
        assert failure_of(answer) is expected, (answer.status_code, answer.text)
        assert len(calls()) == 1

    def test_a_late_answer_is_a_timeout_tried_once(self) -> None:
        answer = ask(H5, "slow", headers={"x-litellm-timeout": "2"})
        assert failure_of(answer) is ModelFailure.UNAVAILABLE, (answer.status_code, answer.text)
        assert len(calls()) == 1

    def test_a_model_outside_the_list_never_leaves(self) -> None:
        for model in ("careevidence-local", "openrouter/openai/gpt-5", "anthropic/claude"):
            assert not failure_of(ask(H5, "hello", model)).retryable
        assert calls() == []

    def test_a_caller_cannot_send_the_request_elsewhere(self) -> None:
        # The proxy answers 401, as if the key were wrong. It is not retried either.
        answer = ask(H5, "hello", api_base="http://example.invalid")
        assert not failure_of(answer).retryable
        assert calls() == []

    @pytest.mark.parametrize(
        "change",
        [
            {"provider": {"order": ["other"]}},
            {"extra_body": {"provider": {"order": ["other"]}}},
            {"models": ["other/model"]},
            {"fallbacks": ["other/model"]},
        ],
        ids=["provider", "extra_body", "models", "fallbacks"],
    )
    def test_a_caller_cannot_change_the_provider_or_the_model(self, change: dict[str, Any]) -> None:
        answer = ask(H5, "hello", **change)
        assert not failure_of(answer).retryable, answer.text
        assert calls() == []

    @pytest.mark.parametrize("header", ["x-litellm-num-retries", "x-litellm-timeout"])
    def test_a_caller_cannot_ask_for_retries_or_more_time(self, header: str) -> None:
        answer = ask(H5, "status 500", headers={header: "61"})
        assert failure_of(answer) is ModelFailure.REQUEST_REJECTED, answer.text
        assert calls() == []

    def test_a_structured_answer_can_be_asked(self) -> None:
        schema = {"name": "answer", "schema": {"type": "object"}}
        wanted = {"type": "json_schema", "json_schema": schema}
        assert ask(H5, "hello", response_format=wanted, seed=1).status_code == 200
        (call,) = calls()
        assert call["body"]["response_format"] == wanted
        assert call["body"]["provider"] == PINNED

    def test_a_budget_key_cannot_manage_the_proxy(self) -> None:
        answer = httpx.post(
            f"{PROXY}/key/generate",
            headers={"Authorization": f"Bearer {H5}"},
            json={"max_budget": 1000},
            timeout=30,
        )
        assert answer.status_code in (401, 403)

    def test_an_exhausted_budget_stops_the_calls(self) -> None:
        key = f"sk-test-{uuid.uuid4().hex}"
        admin("POST", "/key/generate", json={"key": key, "max_budget": 0.01})
        assert ask(key, "hello").status_code == 200
        # The proxy counts after the answer, so its limit is late. The Cost Ledger is not.
        deadline = time.monotonic() + 40
        while (answer := ask(key, "hello")).status_code == 200:
            assert time.monotonic() < deadline, "the budget was never applied"
            time.sleep(2)
        assert failure_of(answer) is ModelFailure.BUDGET_EXHAUSTED, answer.text

    def test_prompts_stay_out_of_the_logs(self) -> None:
        marker = f"marker-{uuid.uuid4().hex}"
        assert ask(H5, marker).status_code == 200
        ask(H5, "status 500", user=marker)
        logs = docker(*COMPOSE, "logs", "llm-proxy")
        assert logs, "no log to search"
        assert marker not in logs


def test_restart_keeps_the_spending() -> None:
    """Alone, after the others: the records must survive, to compare them with the ledger."""
    deadline = time.monotonic() + 90
    while (before := spend(H5)) == 0:
        assert time.monotonic() < deadline, "the spending was never stored"
        time.sleep(3)
    docker(*COMPOSE, "restart", "llm-postgres", "llm-proxy")
    docker(*COMPOSE, "up", "-d", "--wait", "llm-proxy")
    assert spend(H5) >= before
