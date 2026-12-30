"""The case graph store on real PostgreSQL, with the application login (ADR-032), and the named
counts (ADR-033).

Run it with ``uv run poe postgres-up`` and ``uv run poe test-postgres``. What row-level security
hides on its own is in ``test_postgres_rls.py``.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import Engine, text

from careevidence.adapters.aggregates import SqlAggregateReader
from careevidence.adapters.graph import SqlCaseGraphStore
from careevidence.agents.graph.model import CaseGraph
from careevidence.agents.graph.ports import CaseGraphStore
from careevidence.agents.tools.aggregate_tool import AggregateMetric
from careevidence.domain.errors import UpstreamUnavailableError
from tests.agents import test_aggregates as counts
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


@pytest.fixture(scope="module")
def _second_tenant(postgres: PostgresDatabase, _tenant: None) -> None:
    add_tenant(postgres.owner, "tenant_two")


class TestNamedCounts:
    """The tests of T7 on PostgreSQL. They need the owner, see the last one."""

    @pytest.fixture
    def engine(self, postgres: PostgresDatabase, _second_tenant: None) -> Engine:
        with postgres.owner.begin() as connection:
            connection.execute(text("DELETE FROM case_run"))
            connection.execute(text('DELETE FROM "case"'))
        counts.fill(postgres.owner, counts.CASE_ROWS, counts.RUN_ROWS)
        return postgres.owner

    test_by_hand = staticmethod(counts.test_counts_match_the_answers_worked_out_by_hand)
    test_interval = staticmethod(counts.test_interval_includes_its_start_and_not_its_end)
    test_others = staticmethod(counts.test_other_tenants_and_patients_never_change_a_count)
    test_hostile_scope = staticmethod(counts.test_hostile_scope_counts_nothing)
    test_assigned = staticmethod(
        counts.test_tool_counts_only_the_patients_the_directory_assigns_now
    )
    test_tool = staticmethod(counts.test_tool_uses_the_metric_and_the_interval_of_the_call)

    @pytest.mark.security
    @pytest.mark.parametrize("metric", AggregateMetric)
    def test_the_application_cannot_count_before_h5(
        self, postgres: PostgresDatabase, engine: Engine, metric: AggregateMetric
    ) -> None:
        """No row-level security protects these tables yet, so the application has no grant.

        When H5 adds both, the tests above must run with the application login.
        """
        assert SqlAggregateReader(engine).count(counts.SCOPE, metric, None, None)
        with postgres.app.connect() as connection:
            granted = connection.execute(
                text(
                    "SELECT has_table_privilege('\"case\"', 'SELECT')"
                    " OR has_table_privilege('case_run', 'SELECT')"
                )
            ).scalar_one()
        assert granted is False
        with pytest.raises(UpstreamUnavailableError):
            SqlAggregateReader(postgres.app).count(counts.SCOPE, metric, None, None)
