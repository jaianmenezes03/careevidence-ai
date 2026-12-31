"""Which failures of a model call are retried, and the order of the timeouts (ADR-011)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from careevidence.domain.model_calls import ModelCallError, ModelFailure, classify_failure
from careevidence.workflows.model_calls import (
    CLIENT_TIMEOUT,
    MODEL_CALL_RETRY,
    MODEL_CALL_TIMEOUT,
    PROXY_TIMEOUT,
)

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("status", "error_type", "expected"),
    [
        (400, "bad_request_error", ModelFailure.REQUEST_REJECTED),
        (404, None, ModelFailure.REQUEST_REJECTED),
        (418, None, ModelFailure.REQUEST_REJECTED),
        (422, None, ModelFailure.REQUEST_REJECTED),
        (422, "budget_exceeded", ModelFailure.BUDGET_EXHAUSTED),
        (429, "budget_exceeded", ModelFailure.BUDGET_EXHAUSTED),
        (402, None, ModelFailure.BUDGET_EXHAUSTED),
        (403, None, ModelFailure.CONTENT_BLOCKED),
        (403, "key_model_access_denied", ModelFailure.ACCESS_REFUSED),
        (401, None, ModelFailure.ACCESS_REFUSED),
        (408, None, ModelFailure.UNAVAILABLE),
        (429, None, ModelFailure.UNAVAILABLE),
        (500, None, ModelFailure.UNAVAILABLE),
        (503, None, ModelFailure.UNAVAILABLE),
    ],
)
def test_each_http_error_has_one_failure(
    status: int, error_type: str | None, expected: ModelFailure
) -> None:
    assert classify_failure(status, error_type) is expected


def test_temporal_repeats_only_an_unavailable_model() -> None:
    refused = set(MODEL_CALL_RETRY.non_retryable_error_types or ())
    assert refused == {f.value for f in ModelFailure} - {ModelFailure.UNAVAILABLE.value}
    assert MODEL_CALL_RETRY.maximum_attempts == 3


@pytest.mark.parametrize("failure", ModelFailure)
def test_the_error_code_is_the_type_that_temporal_compares(failure: ModelFailure) -> None:
    # The worker turns the code into the type of the application error.
    assert ModelCallError(failure).code == failure.value


@pytest.mark.parametrize("name", ["local", "reference"])
def test_the_timeouts_grow_from_the_proxy_to_the_activity(name: str) -> None:
    config = yaml.safe_load((ROOT / f"deploy/litellm/{name}.yaml").read_text(encoding="utf-8"))
    seconds = PROXY_TIMEOUT.total_seconds()
    assert config["litellm_settings"]["request_timeout"] == seconds
    assert config["router_settings"]["timeout"] == seconds
    for model in config["model_list"]:
        assert model["litellm_params"]["timeout"] == seconds
        assert model["litellm_params"]["stream_timeout"] == seconds
    assert PROXY_TIMEOUT < CLIENT_TIMEOUT < MODEL_CALL_TIMEOUT
