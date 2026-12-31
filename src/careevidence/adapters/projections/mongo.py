"""The optional MongoDB projection (ADR-021). It needs the dependency group ``mongo``."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pymongo
from bson.errors import BSONError
from pymongo.errors import DocumentTooLarge, DuplicateKeyError, PyMongoError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from careevidence.adapters.projections.mongo_documents import (
    ENTITIES,
    RECORDS,
    entity_document,
    entity_from,
    one_entity,
    one_kind,
    record_documents,
    record_from,
)
from careevidence.domain.errors import UpstreamUnavailableError, ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.projections import ProjectedEntity, ProjectionKind, ProjectionRecord

_CONNECT_MS = 5_000
_OPERATION_SECONDS = 30
_PROBE_SECONDS = 2
_ATTEMPTS = 3


class MongoProjectionStore:
    """Implements ``ProjectionStore``. Each entity and each record is one small document.

    MongoDB has no row-level security. The isolation is here: every query comes from a scope, and
    the login can only touch these two collections.
    """

    name = "mongo"

    def __init__(self, client: Any) -> None:
        self._client = client
        database = client.get_default_database()
        self._entities = database[ENTITIES]
        self._records = database[RECORDS]

    def apply(self, scope: FhirScope, entity: ProjectedEntity) -> bool:
        return self._write(scope, entity, newest_replaced=entity.version - 1)

    def repair(self, scope: FhirScope, entity: ProjectedEntity) -> bool:
        return self._write(scope, entity, newest_replaced=entity.version)

    def get(self, scope: FhirScope, entity_id: str) -> ProjectedEntity | None:
        query = one_entity(scope, entity_id)

        def read(session: Any) -> ProjectedEntity | None:
            stored = self._entities.find_one(query, session=session)
            if stored is None:
                return None
            return entity_from(stored, self._records.find(query, session=session))

        return self._transaction(read)

    def find(self, scope: FhirScope, kind: ProjectionKind) -> tuple[ProjectionRecord, ...]:
        query = one_kind(scope, kind)
        rows = self._transaction(lambda session: list(self._records.find(query, session=session)))
        rows.sort(key=lambda row: (row["entity_id"], row["record_id"]))
        return tuple(record_from(row) for row in rows)

    def _write(self, scope: FhirScope, entity: ProjectedEntity, newest_replaced: int) -> bool:
        query = one_entity(scope, entity.entity_id)
        header = entity_document(scope, entity)
        records = record_documents(scope, entity)
        # The counter makes every write change the entity. Without it, a repair of the same
        # version would not conflict with a newer write, and the records of both could stay.
        change = {
            "$set": {"version": entity.version, "tombstoned": entity.tombstoned},
            "$inc": {"writes": 1},
        }

        def replace(session: Any) -> bool:
            stored = self._entities.find_one(query, session=session)
            if stored is None:
                self._entities.insert_one({**header, "writes": 1}, session=session)
            elif stored["version"] > newest_replaced:
                return False
            else:
                self._entities.update_one(query, change, session=session)
            self._records.delete_many(query, session=session)
            if records:
                self._records.insert_many(records, session=session)
            return True

        for _ in range(_ATTEMPTS):
            try:
                return self._transaction(replace)
            except DuplicateKeyError:
                # Another process created the entity first. Now its version can be compared.
                continue
        raise UpstreamUnavailableError

    def _transaction[T](self, work: Callable[[Any], T]) -> T:
        """Run on one state of the data. The driver repeats it after a conflict."""
        with (
            _driver_errors(),
            pymongo.timeout(_OPERATION_SECONDS),
            self._client.start_session() as session,
        ):
            result: T = session.with_transaction(
                work,
                read_concern=ReadConcern("snapshot"),
                write_concern=WriteConcern("majority"),
            )
        return result


class MongoHealthProbe:
    """Implements ``HealthCheckPort``. A wrong login is not ready either."""

    name = "mongo"

    def __init__(self, client: Any) -> None:
        self._client = client

    def is_ready(self) -> bool:
        try:
            with pymongo.timeout(_PROBE_SECONDS):
                self._client.admin.command("ping")
        except PyMongoError:
            return False
        return True


def open_client(url: str) -> Any:
    """Prepare a client. It connects on the first use, so a stopped server is found later."""
    # At DEBUG the driver logs whole commands, with patient data.
    logging.getLogger("pymongo").setLevel(logging.WARNING)
    try:
        client: Any = pymongo.MongoClient(
            url,
            connectTimeoutMS=_CONNECT_MS,
            serverSelectionTimeoutMS=_CONNECT_MS,
            appname="careevidence",
        )
        client.get_default_database()
    except (PyMongoError, ValueError):
        # The message of the driver can quote the URL, which has the password.
        raise ValidationError(
            "CAREEVIDENCE_MONGO_URL is not a valid URL with a database."
        ) from None
    return client


@contextmanager
def _driver_errors() -> Iterator[None]:
    """Replace driver errors, because they can quote stored values."""
    try:
        yield
    except DuplicateKeyError:
        raise
    except (BSONError, DocumentTooLarge, OverflowError):
        raise ValidationError("A value does not fit the database.") from None
    except PyMongoError:
        raise UpstreamUnavailableError from None
