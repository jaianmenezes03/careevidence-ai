"""The case graph store on real PostgreSQL, with the application login (ADR-032).

Run it with ``uv run poe postgres-up`` and ``uv run poe test-postgres``. What row-level security
hides on its own is in ``test_postgres_rls.py``.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from careevidence.adapters.graph import SqlCaseGraphStore
from careevidence.agents.graph.model import CaseGraph
from careevidence.agents.graph.ports import CaseGraphStore
from careevidence.domain.errors import UpstreamUnavailableError
from tests.agents.graph_store_contract import SCOPE, SMALL_GRAPH, GraphStoreContract, ask, graph_of
from tests.agents.test_graph_derivation import VISIT
from tests.agents.test_graph_sql import add_tenant, check_corpus_answers, save, stored
from tests.integration.conftest import PostgresDatabase

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def _tenant(postgres: PostgresDatabase) -> None:
    add_tenant(postgres.owner, SCOPE.patient.tenant_id)


def remove_graphs(postgres: PostgresDatabase) -> None:
    with postgres.admin.begin() as connection:
        connection.execute(text("DELETE FROM graph_edge"))
        connection.execute(text("DELETE FROM case_graph"))


@pytest.fixture(autouse=True)
def _empty(postgres: PostgresDatabase) -> None:
    remove_graphs(postgres)


class TestPostgresStore(GraphStoreContract):
    @pytest.fixture(autouse=True)
    def _database(self, postgres: PostgresDatabase) -> None:
        self.postgres = postgres

    def build(self, graphs: Sequence[CaseGraph]) -> CaseGraphStore:
        remove_graphs(self.postgres)
        save(self.postgres.app, *graphs)
        return SqlCaseGraphStore(self.postgres.app)


@pytest.mark.parametrize("split", ["train", "selection"])
def test_corpus_answers_equal_the_reference_store(postgres: PostgresDatabase, split: str) -> None:
    check_corpus_answers(postgres.app, split)


@pytest.fixture
def full_disk(postgres: PostgresDatabase) -> Iterator[None]:
    """New edges are refused, after the old ones were deleted in the same transaction."""
    with postgres.admin.begin() as connection:
        connection.execute(
            text("ALTER TABLE graph_edge ADD CONSTRAINT full_disk CHECK (false) NOT VALID")
        )
    yield
    with postgres.admin.begin() as connection:
        connection.execute(text("ALTER TABLE graph_edge DROP CONSTRAINT full_disk"))


@pytest.fixture
def saved(postgres: PostgresDatabase, _empty: None) -> list[tuple[object, ...]]:
    save(postgres.app, SMALL_GRAPH)
    return stored(postgres.admin)


def test_failed_rebuild_leaves_the_old_graph(
    postgres: PostgresDatabase, saved: list[tuple[object, ...]], full_disk: None
) -> None:
    with pytest.raises(UpstreamUnavailableError):
        save(postgres.app, graph_of(VISIT))
    assert saved
    assert stored(postgres.admin) == saved


def test_a_reader_sees_one_whole_graph_during_rebuilds(postgres: PostgresDatabase) -> None:
    graphs = (SMALL_GRAPH, graph_of(VISIT))
    store = SqlCaseGraphStore(postgres.app)
    whole = []
    for graph in graphs:
        save(postgres.app, graph)
        whole.append(store.traverse(SCOPE, ask()))
    assert whole[0] != whole[1]

    with ThreadPoolExecutor(3) as pool:
        rebuilds = pool.submit(lambda: [save(postgres.app, graph) for graph in graphs * 25])
        reads = [pool.submit(store.traverse, SCOPE, ask()) for _ in range(100)]
        assert all(read.result() in whole for read in reads)
        rebuilds.result()


def test_parallel_rebuilds_leave_one_whole_graph(postgres: PostgresDatabase) -> None:
    """The one that loses fails and can be repeated. It never adds its edges to the other."""
    graphs = (SMALL_GRAPH, graph_of(VISIT))
    expected = []
    for graph in graphs:
        save(postgres.app, graph)
        expected.append(stored(postgres.admin))

    def rebuild(graph: CaseGraph) -> bool:
        try:
            save(postgres.app, graph)
        except UpstreamUnavailableError:
            return False
        return True

    for _ in range(10):
        with ThreadPoolExecutor(4) as pool:
            assert any(pool.map(rebuild, graphs * 2))
        assert stored(postgres.admin) in expected
