"""How Temporal runs a model call. It is the only owner of retries (ADR-011, ADR-027)."""

from __future__ import annotations

from datetime import timedelta

from temporalio.common import RetryPolicy

from careevidence.domain.model_calls import ModelFailure

# Each limit is above the one inside it, so the activity always sees the error of the proxy and
# never leaves a call that still costs money. The proxy has its own in ``deploy/litellm/``.
PROXY_TIMEOUT = timedelta(seconds=60)
CLIENT_TIMEOUT = timedelta(seconds=75)
MODEL_CALL_TIMEOUT = timedelta(seconds=90)  # start-to-close of the activity

MODEL_CALL_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=3.0,
    maximum_interval=timedelta(seconds=30),
    maximum_attempts=3,
    non_retryable_error_types=[failure.value for failure in ModelFailure if not failure.retryable],
)
