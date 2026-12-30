"""The search tables outside a server: the vector text, the marks and the SQL of PostgreSQL."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, insert, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateTable

from careevidence.adapters.db import (
    Vector,
    build_engine,
    metadata,
    search_index_table,
    search_patient_chunk_table,
)
from tests.contract.search_rows import index_row

pytestmark = pytest.mark.unit

DIALECT = postgresql.dialect()  # type: ignore[no-untyped-call]


@pytest.fixture
def engine() -> Iterator[Engine]:
    engine = build_engine("sqlite+pysqlite:///:memory:")
    metadata.create_all(engine)
    yield engine
    engine.dispose()


def test_a_vector_is_written_and_read_as_pgvector_text() -> None:
    write = Vector().bind_processor(DIALECT)
    read = Vector().result_processor(DIALECT, None)
    assert write((1, -0.5, 1e-07)) == "[1.0,-0.5,1e-07]"
    assert read("[1,-0.5,1e-07]") == (1.0, -0.5, 1e-07)
    assert (write(None), read(None)) == (None, None)


def test_postgresql_gets_the_type_and_a_typed_parameter() -> None:
    table = search_patient_chunk_table
    assert "embedding vector NOT NULL" in str(CreateTable(table).compile(dialect=DIALECT))
    query = select(table.c.chunk_id).order_by(table.c.embedding.op("<#>")((1.0, 0.0)))
    assert "embedding <#> %(embedding_1)s::vector" in str(query.compile(dialect=DIALECT))


def test_an_alias_has_one_live_index_and_any_number_of_unpublished_ones(engine: Engine) -> None:
    table = search_index_table
    rows = [index_row(f"documents--b{number}") for number in range(3)]
    with engine.begin() as connection:
        connection.execute(insert(table), rows)
        connection.execute(
            update(table).where(table.c.index_name == "documents--b0").values(mark="live")
        )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            update(table).where(table.c.index_name == "documents--b1").values(mark="live")
        )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(update(table).values(mark="other"))
