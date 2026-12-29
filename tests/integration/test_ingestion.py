"""The command on real PostgreSQL, Garage and the parser container. A missing one is a failure.

Run it with ``uv run poe postgres-up``, ``uv run poe objects-up``, ``uv run poe parser-models``,
``uv run poe parser-build`` and ``uv run poe test-documents``. The workflow ``Document Parser``
does the same.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from typer.testing import CliRunner

from careevidence.adapters.config import Settings
from careevidence.adapters.db import metadata
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.objects import S3ObjectStore, open_s3_object_store
from careevidence.cli.main import app
from careevidence.domain.documents import version_as_of
from careevidence.domain.fhir import FhirScope
from tests.integration.conftest import PostgresDatabase
from tests.integration.test_docling import TAG
from tests.integration.test_object_store import ACCESS_KEY, SECRET_KEY

pytestmark = pytest.mark.integration

TABLE_PATIENT = FhirScope("actor_1", "tenant_alpha", "patient_syn_02")
CORRECTED_PATIENT = FhirScope("actor_1", "tenant_alpha", "patient_syn_04")
EXPECTED = 11  # originals of the two patients


def _ingest() -> tuple[int, dict[str, Any]]:
    arguments = ["ingest-documents"]
    for scope in (TABLE_PATIENT, CORRECTED_PATIENT):
        arguments += ["--patient", scope.patient_id]
    result = CliRunner().invoke(app, arguments)
    return result.exit_code, json.loads(result.output.splitlines()[-1])


@pytest.fixture(scope="module")
def objects() -> S3ObjectStore:
    credentials: dict[str, Any] = {
        "object_store_access_key": ACCESS_KEY,
        "object_store_secret_key": SecretStr(SECRET_KEY),
    }
    return open_s3_object_store(Settings(**credentials))


@pytest.fixture(scope="module")
def first_run(postgres: PostgresDatabase) -> Iterator[tuple[int, dict[str, Any]]]:
    """Run the command once with the application login. The settings stay for the module."""
    inspect = ["docker", "image", "inspect", "--format", "{{.Id}}", TAG]
    image = subprocess.run(inspect, capture_output=True, text=True, check=True).stdout.strip()  # noqa: S603
    with pytest.MonkeyPatch.context() as patch:
        url = postgres.app.url.render_as_string(hide_password=False)
        patch.setenv("CAREEVIDENCE_DATABASE_URL", url)
        patch.setenv("CAREEVIDENCE_OBJECT_STORE_ACCESS_KEY", ACCESS_KEY)
        patch.setenv("CAREEVIDENCE_OBJECT_STORE_SECRET_KEY", SECRET_KEY)
        patch.setenv("CAREEVIDENCE_PARSER_IMAGE", image)
        yield _ingest()


@pytest.fixture
def repository(postgres: PostgresDatabase) -> SqlDocumentRepository:
    return SqlDocumentRepository(postgres.app, SystemClock())


def _stored(postgres: PostgresDatabase, objects: S3ObjectStore) -> dict[str, list[Any]]:
    with postgres.admin.connect() as connection:
        rows: dict[str, list[Any]] = {
            table.name: sorted(map(tuple, connection.execute(select(table))), key=repr)
            for table in metadata.sorted_tables
        }
    return {**rows, "objects": list(objects.list_keys("tenant_alpha"))}


def test_every_document_reaches_the_last_state(first_run: tuple[int, dict[str, Any]]) -> None:
    code, summary = first_run
    assert summary["attention"] == []
    assert summary["documents"] == {"UNEMBEDDED": EXPECTED}
    assert code == 0


@pytest.mark.usefixtures("first_run")
def test_a_repeated_run_creates_no_row_object_or_event(
    postgres: PostgresDatabase, objects: S3ObjectStore
) -> None:
    before = _stored(postgres, objects)
    assert len(before["document_version"]) == EXPECTED
    assert len(before["outbox_event"]) == 4 * EXPECTED
    assert _ingest()[0] == 0
    assert _stored(postgres, objects) == before


@pytest.mark.usefixtures("first_run")
def test_a_value_of_the_table_is_in_a_chunk_that_points_at_its_row(
    repository: SqlDocumentRepository,
) -> None:
    key = (TABLE_PATIENT, "labdoc_syn_02", "v1")
    tables = [block for block in repository.get_parsed(*key).blocks if block.cells]
    children = [child for parent in repository.get_chunks(*key) for child in parent.children]
    assert tables
    for table in tables:
        for cell in table.cells:
            assert any(
                cell.text in child.text and source.block_id == table.block_id
                for child in children
                for source in child.sources
            )


@pytest.mark.usefixtures("first_run")
def test_the_old_version_stays_readable_before_its_correction(
    repository: SqlDocumentRepository, objects: S3ObjectStore
) -> None:
    versions = repository.list_versions(CORRECTED_PATIENT, "doc_syn_007_01")
    first, second = versions
    before = second.recorded_at - timedelta(microseconds=1)
    assert version_as_of(versions, before, tombstoned_at=None) == first
    assert version_as_of(versions, second.recorded_at, tombstoned_at=None) == second
    assert objects.read(first) != objects.read(second)
    assert repository.get_chunks(CORRECTED_PATIENT, "doc_syn_007_01", "v1")
