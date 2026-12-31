"""Choose the projection backend by configuration. There is no fallback to another one."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from types import ModuleType

from sqlalchemy import Engine

from careevidence.adapters.config import ProjectionBackend, Settings
from careevidence.adapters.projections.postgres import SqlProjectionStore
from careevidence.domain.errors import ValidationError
from careevidence.domain.ports import HealthCheckPort, ProjectionStore


@contextmanager
def open_projection_store(settings: Settings, application: Engine) -> Iterator[ProjectionStore]:
    if settings.projection_backend is ProjectionBackend.POSTGRES:
        yield SqlProjectionStore(application)
        return
    mongo, url = _mongo(settings)
    client = mongo.open_client(url)
    try:
        yield mongo.MongoProjectionStore(client)
    finally:
        client.close()


def projection_probes(settings: Settings) -> list[HealthCheckPort]:
    """MongoDB is part of readiness only when it is the chosen backend."""
    if settings.projection_backend is ProjectionBackend.POSTGRES:
        return []
    mongo, url = _mongo(settings)
    return [mongo.MongoHealthProbe(mongo.open_client(url))]


def _mongo(settings: Settings) -> tuple[ModuleType, str]:
    if settings.mongo_url is None:
        raise ValidationError("CAREEVIDENCE_MONGO_URL is mandatory for the MongoDB projection.")
    try:
        from careevidence.adapters.projections import mongo
    except ModuleNotFoundError:
        raise ValidationError(
            "The MongoDB projection needs its packages: uv sync --group mongo."
        ) from None
    return mongo, settings.mongo_url.get_secret_value()
