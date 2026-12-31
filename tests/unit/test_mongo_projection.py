"""The MongoDB projection without its driver or a server: documents, choice of backend, profile."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import SecretStr

from careevidence.adapters.config import ProjectionBackend, Settings
from careevidence.adapters.db import build_engine
from careevidence.adapters.projections.backends import open_projection_store, projection_probes
from careevidence.adapters.projections.mongo_documents import (
    MAX_RECORD_BYTES,
    entity_document,
    entity_from,
    one_entity,
    one_kind,
    record_documents,
)
from careevidence.adapters.projections.postgres import SqlProjectionStore
from careevidence.domain.errors import ValidationError
from careevidence.domain.projections import ProjectedEntity, ProjectionKind, ProjectionRecord
from tests.contract.document_repository_contract import new_scope
from tests.contract.projection_contract import KIND, entity

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SERVICES: dict[str, Any] = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))[
    "services"
]
PROFILE = {name: s for name, s in SERVICES.items() if "mongo" in s["profiles"]}
PROJECT: dict[str, Any] = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _with_body(body: dict[str, Any]) -> ProjectedEntity:
    return ProjectedEntity("e", 1, (ProjectionRecord(ProjectionKind.CHUNK, "r", body),))


def test_every_filter_names_the_tenant_and_the_patient_as_plain_values() -> None:
    scope = new_scope()
    owner = {"tenant_id": {"$eq": scope.tenant_id}, "patient_id": {"$eq": scope.patient_id}}
    assert one_kind(scope, KIND) == {**owner, "kind": {"$eq": KIND.value}}
    # A value that looks like an operator is only compared, never run.
    attack: Any = {"$ne": None}
    assert one_entity(scope, attack) == {**owner, "entity_id": {"$eq": attack}}


def test_documents_carry_the_owner_and_give_the_same_entity_back() -> None:
    scope, given = new_scope(), entity("e", 3, "é ☃", "b")
    stored, records = entity_document(scope, given), record_documents(scope, given)
    for document in (stored, *records):
        assert (document["tenant_id"], document["patient_id"]) == (
            scope.tenant_id,
            scope.patient_id,
        )
        assert document["_id"].items() <= document.items()
    assert len({str(document["_id"]) for document in records}) == 2
    assert entity_from(stored, reversed(records)) == given


def test_a_record_is_refused_just_above_the_limit() -> None:
    frame = len('{"text": ""}')
    fits = _with_body({"text": "x" * (MAX_RECORD_BYTES - frame)})
    assert len(record_documents(new_scope(), fits)) == 1
    # Two bytes for each letter: the limit counts bytes, not characters.
    for text in ("x" * (MAX_RECORD_BYTES - frame + 1), "é" * (MAX_RECORD_BYTES // 2)):
        with pytest.raises(ValidationError, match="too large"):
            record_documents(new_scope(), _with_body({"text": text}))


@pytest.mark.parametrize(
    "body",
    [
        {"$where": "1"},
        {"a": [{"$ref": "projection_record", "$id": 1}]},
        {"a": float("nan")},
        {"a": {1, 2}},
    ],
)
def test_a_body_that_would_not_come_back_equal_is_refused(body: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        record_documents(new_scope(), _with_body(body))


def test_postgres_is_the_default_and_never_loads_the_driver() -> None:
    settings = Settings(_env_file=None)
    assert settings.projection_backend is ProjectionBackend.POSTGRES
    assert projection_probes(settings) == []
    engine = build_engine("sqlite+pysqlite:///:memory:")
    with open_projection_store(settings, engine) as store:
        assert isinstance(store, SqlProjectionStore)
    engine.dispose()
    code = (
        "import sys; from careevidence.api.app import create_app; import careevidence.cli.main;"
        " create_app(); sys.exit(any(name in sys.modules for name in ('pymongo', 'bson')))"
    )
    assert subprocess.run([sys.executable, "-c", code], cwd=ROOT).returncode == 0  # noqa: S603


def test_mongodb_without_a_url_or_without_its_packages_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chosen = Settings(_env_file=None, projection_backend=ProjectionBackend.MONGO, mongo_url=None)
    with pytest.raises(ValidationError, match="CAREEVIDENCE_MONGO_URL is mandatory"):
        projection_probes(chosen)
    monkeypatch.delitem(sys.modules, "careevidence.adapters.projections.mongo", raising=False)
    monkeypatch.setitem(sys.modules, "pymongo", None)
    secret = SecretStr("mongodb://app:hidden@127.0.0.1/careevidence")
    with pytest.raises(ValidationError, match="--group mongo") as refused:
        projection_probes(chosen.model_copy(update={"mongo_url": secret}))
    assert "hidden" not in str(refused.value)
    assert "hidden" not in repr(Settings(_env_file=None, mongo_url=secret))


def test_the_profile_is_optional_pinned_bounded_and_local() -> None:
    assert set(PROFILE) == {"mongo", "mongo-init", "mongot"}
    for name, service in PROFILE.items():
        assert service["profiles"] == ["mongo"], name
        assert "@sha256:" in service["image"] and "mem_limit" in service, name
    published = {name: s["ports"] for name, s in PROFILE.items() if "ports" in s}
    assert set(published) == {"mongo"}
    assert all(port.startswith("127.0.0.1:") for port in published["mongo"])
    needed_by = {n for n, s in SERVICES.items() if set(s.get("depends_on", {})) & set(PROFILE)}
    assert needed_by <= set(PROFILE)


def test_the_server_has_access_control_and_each_login_its_own_password() -> None:
    start = (ROOT / "deploy/mongo/start-mongod.sh").read_text(encoding="utf-8")
    assert "--keyFile" in start and "--replSet" in start
    passwords = PROFILE["mongo-init"]["environment"]
    names = {"MONGO_ADMIN_PASSWORD", "MONGO_APP_PASSWORD", "MONGO_SEARCH_PASSWORD"}
    assert len({passwords[name] for name in names}) == 3
    assert names & set(PROFILE["mongot"]["environment"]) == {"MONGO_SEARCH_PASSWORD"}


def test_mounted_files_exist_with_unix_line_endings() -> None:
    mounts = [v for s in PROFILE.values() for v in s.get("volumes", []) if v.startswith("./")]
    assert len(mounts) == 4
    for mount in mounts:
        assert mount.endswith(":ro"), mount
        assert b"\r\n" not in (ROOT / mount.split(":")[0]).read_bytes(), mount


def test_the_driver_is_never_installed_by_default_or_used_by_the_core() -> None:
    installed = str([PROJECT["project"]["dependencies"], PROJECT["dependency-groups"]["dev"]])
    assert "mongo" not in installed
    guarded = {
        source
        for contract in PROJECT["tool"]["importlinter"]["contracts"]
        if {"pymongo", "bson"} <= set(contract.get("forbidden_modules", []))
        for source in contract["source_modules"]
    }
    assert guarded == {"careevidence.domain", "careevidence.application"}
