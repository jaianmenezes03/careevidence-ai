"""Tests for log redaction and synthetic secret-pattern detection."""

from __future__ import annotations

import pytest

from careevidence.security.redaction import contains_secret_pattern, redact_sensitive_text


@pytest.mark.unit
def test_redact_sensitive_text_masks_pii_and_tokens() -> None:
    raw = (
        "Synthetic patient ssn=123-45-6789 email=reviewer@example.org "
        "auth=Bearer eyJhbGciOiJIUzI1NiJ9.synthetic_payload_value"
    )
    redacted = redact_sensitive_text(raw)
    assert "123-45-6789" not in redacted
    assert "reviewer@example.org" not in redacted
    assert "synthetic_payload_value" not in redacted
    assert "[REDACTED_SSN]" in redacted
    assert "[REDACTED_EMAIL]" in redacted
    assert "[REDACTED_TOKEN]" in redacted


@pytest.mark.unit
def test_secret_detector_flags_synthetic_fixture_pattern_without_real_secret() -> None:
    # Constructed dynamically in memory so no real or static secret pattern is committed.
    synthetic_aws_like = "AKIA" + "0" * 16
    synthetic_sk_like = "sk-" + "A" * 24
    assert contains_secret_pattern(synthetic_aws_like) is True
    assert contains_secret_pattern(synthetic_sk_like) is True
    assert contains_secret_pattern("normal synthetic case run status=QUEUED") is False
