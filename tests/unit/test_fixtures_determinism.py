"""Determinism tests for the H0 synthetic fixture generator and compose.yaml validity."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from careevidence.ingestion.fixtures import generate_h0_fixture


@pytest.mark.unit
def test_h0_fixture_is_deterministic_without_credentials() -> None:
    first = generate_h0_fixture(seed=202601)
    second = generate_h0_fixture(seed=202601)
    different_seed = generate_h0_fixture(seed=202602)

    assert first.sha256 == second.sha256
    assert [c.case_id for c in first.cases] == [c.case_id for c in second.cases]
    assert len(first.cases) == 4
    assert {c.tenant_id for c in first.cases} == {"tenant_alpha", "tenant_beta"}
    assert first.sha256 != different_seed.sha256


@pytest.mark.unit
def test_compose_yaml_valid_and_pinned_no_floating_tags() -> None:
    compose_path = Path(__file__).resolve().parents[2] / "compose.yaml"
    data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    assert "services" in data
    for name, svc in data["services"].items():
        image: str = svc["image"]
        assert ":latest" not in image, f"Service {name} uses floating :latest tag"
        for port in svc.get("ports", []):
            assert str(port).startswith("127.0.0.1:"), f"Service {name} port not localhost-bound"


@pytest.mark.unit
def test_fhir_profile_starts_only_a_bounded_and_pinned_hapi() -> None:
    compose_path = Path(__file__).resolve().parents[2] / "compose.yaml"
    services = yaml.safe_load(compose_path.read_text(encoding="utf-8"))["services"]
    assert [n for n, s in services.items() if "fhir" in s["profiles"]] == ["hapi-fhir"]
    hapi = services["hapi-fhir"]
    assert "@sha256:" in hapi["image"]
    assert hapi["mem_limit"] == "2g"
    assert "healthcheck" not in hapi  # the image has no shell to run one


@pytest.mark.unit
def test_objects_profile_starts_only_a_bounded_and_pinned_garage() -> None:
    root = Path(__file__).resolve().parents[2]
    services = yaml.safe_load((root / "compose.yaml").read_text(encoding="utf-8"))["services"]
    assert [n for n, s in services.items() if "objects" in s["profiles"]] == ["object-store"]
    garage = services["object-store"]
    assert "@sha256:" in garage["image"]
    assert garage["mem_limit"] == "512m"
    config = next(v for v in garage["volumes"] if v.endswith(":/etc/garage.toml:ro"))
    assert (root / config.split(":")[0]).is_file()
