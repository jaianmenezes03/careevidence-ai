"""Offline checks of the local Temporal profile and its settings (ADR-027)."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from careevidence.adapters.config import Settings

ROOT = Path(__file__).resolve().parents[2]
COMPOSE: dict[str, Any] = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
TEMPORAL: dict[str, Any] = {
    name: service
    for name, service in COMPOSE["services"].items()
    if "temporal" in service["profiles"]
}


@pytest.mark.unit
def test_profile_starts_only_bounded_and_pinned_temporal_services() -> None:
    assert set(TEMPORAL) == {
        "temporal-postgres",
        "temporal-schema",
        "temporal",
        "temporal-namespace",
        "temporal-ui",
    }
    for name, service in TEMPORAL.items():
        assert service["profiles"] == ["temporal"], name
        assert "@sha256:" in service["image"], name
        assert "mem_limit" in service, name


@pytest.mark.unit
def test_only_the_server_and_ui_publish_ports_on_localhost() -> None:
    published = {name: s["ports"] for name, s in TEMPORAL.items() if "ports" in s}
    assert set(published) == {"temporal", "temporal-ui"}
    assert all(p.startswith("127.0.0.1:") for ports in published.values() for p in ports)


@pytest.mark.unit
def test_temporal_database_is_reachable_only_by_the_server_and_schema_job() -> None:
    assert COMPOSE["networks"]["temporal-data"]["internal"] is True
    members = {
        n for n, s in COMPOSE["services"].items() if "temporal-data" in s.get("networks", [])
    }
    assert members == {"temporal-postgres", "temporal-schema", "temporal"}
    assert TEMPORAL["temporal-postgres"]["networks"] == ["temporal-data"]


@pytest.mark.unit
def test_server_uses_its_own_unprivileged_role() -> None:
    application = COMPOSE["services"]["postgres"]["environment"]
    database = TEMPORAL["temporal-postgres"]["environment"]
    server = TEMPORAL["temporal"]["environment"]
    assert server["POSTGRES_USER"] == "temporal"
    assert server["POSTGRES_USER"] != database["POSTGRES_USER"]
    passwords = {
        application["POSTGRES_PASSWORD"],
        database["POSTGRES_PASSWORD"],
        server["POSTGRES_PWD"],
    }
    assert len(passwords) == 3
    script = (ROOT / "deploy/temporal/init-databases.sh").read_text(encoding="utf-8")
    assert "NOSUPERUSER NOCREATEDB NOCREATEROLE" in script
    assert (
        "REVOKE CONNECT ON DATABASE postgres, temporal, temporal_visibility FROM PUBLIC" in script
    )


@pytest.mark.unit
def test_server_makes_no_version_check_and_ui_is_read_only() -> None:
    assert TEMPORAL["temporal"]["environment"]["TEMPORAL_VERSION_CHECK_DISABLED"] == "1"
    ui = TEMPORAL["temporal-ui"]["environment"]
    assert ui["TEMPORAL_DISABLE_WRITE_ACTIONS"] == "true"
    assert ui["TEMPORAL_DISABLE_NEWS_FETCH"] == "true"


@pytest.mark.unit
def test_mounted_files_exist_with_unix_line_endings() -> None:
    mounts = [v for s in TEMPORAL.values() for v in s.get("volumes", []) if v.startswith("./")]
    assert len(mounts) == 4
    for mount in mounts:
        assert mount.endswith(":ro"), mount
        assert b"\r\n" not in (ROOT / mount.split(":")[0]).read_bytes(), mount


@pytest.mark.unit
def test_settings_default_to_the_local_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CAREEVIDENCE_TEMPORAL_ADDRESS", raising=False)
    monkeypatch.delenv("CAREEVIDENCE_TEMPORAL_NAMESPACE", raising=False)
    settings = Settings(_env_file=None)
    assert settings.temporal_address == "127.0.0.1:7233"
    namespace = TEMPORAL["temporal-namespace"]["environment"]["NAMESPACE"]
    assert namespace == f"${{CAREEVIDENCE_TEMPORAL_NAMESPACE:-{settings.temporal_namespace}}}"
    with pytest.raises(ValidationError):
        Settings(_env_file=None, temporal_namespace="")


@pytest.mark.unit
def test_domain_and_application_may_not_import_temporal() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    guarded = {
        source
        for contract in config["tool"]["importlinter"]["contracts"]
        if "temporalio" in contract.get("forbidden_modules", [])
        for source in contract["source_modules"]
    }
    assert guarded == {"careevidence.domain", "careevidence.application"}
