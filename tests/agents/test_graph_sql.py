"""The SQL store on SQLite: the shared contract, equality with the reference store and rebuilds."""

from __future__ import annotations

import itertools
import traceback
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import Engine, event, func, insert, select, text, update

from careevidence.adapters.db import (
    build_engine,
    case_graph_table,
    graph_edge_table,
    metadata,
    tenant_table,
)
from careevidence.adapters.graph import SqlCaseGraphStore, SqlCaseGraphWriter
from careevidence.adapters.graph.rows import scope_key
from careevidence.adapters.graph.sql import _within_reach
from careevidence.agents.graph.derive import derive_case_graph
from careevidence.agents.graph.memory import InMemoryCaseGraphStore
from careevidence.agents.graph.model import CaseGraph, EdgeKind
from careevidence.agents.graph.ports import (
    CaseGraphStore,
    CaseScope,
    Direction,
    Traversal,
    TraversalQuery,
)
from careevidence.domain.errors import (
    CareEvidenceError,
    NotFoundError,
    UpstreamDataError,
    UpstreamUnavailableError,
)
from careevidence.domain.fhir import FhirReference, FhirScope, ResourceView
from tests.agents.graph_store_contract import (
    ALL_KINDS,
    LATER,
    SCOPE,
    SMALL_GRAPH,
    GraphStoreContract,
    ask,
    graph_of,
    reached,
)
from tests.agents.test_graph_derivation import (
    AS_OF,
    FORM,
    PATIENT,
    REPORT,
    VISIT,
    corpus_contexts,
    view,
)
from tests.contract.document_repository_contract import seed_tenants

HOSTILE = [
    "' OR '1'='1",
    "patient_1' --",
    "x'; DROP TABLE graph_edge; --",
    "%",
    "patient__",
    ":tenant_id",
]


def create_tables(engine: Engine) -> None:
    metadata.create_all(engine)
    seed_tenants(engine)
    add_tenant(engine, SCOPE.patient.tenant_id)


def add_tenant(engine: Engine, tenant_id: str) -> None:
    row = {"tenant_id": tenant_id, "name": tenant_id, "created_at": AS_OF}
    with engine.begin() as connection:
        connection.execute(insert(tenant_table).values(row))


def open_database(folder: Path) -> Engine:
    engine = build_engine(f"sqlite+pysqlite:///{folder / 'graph.sqlite3'}")
    create_tables(engine)
    return engine


def save(engine: Engine, *graphs: CaseGraph) -> None:
    writer = SqlCaseGraphWriter(engine)
    for graph in graphs:
        writer.replace(FhirScope("builder", graph.tenant_id, graph.patient_id), graph)


def stored(engine: Engine) -> list[tuple[object, ...]]:
    with engine.connect() as connection:
        return [
            tuple(row)
            for table in (case_graph_table, graph_edge_table)
            for row in connection.execute(select(table).order_by(*table.primary_key))
        ]


def outcome(store: CaseGraphStore, scope: CaseScope, query: TraversalQuery) -> Traversal | str:
    try:
        return store.traverse(scope, query)
    except CareEvidenceError as error:
        return error.code


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = open_database(tmp_path)
    yield engine
    engine.dispose()


class TestSqliteStore(GraphStoreContract):
    @pytest.fixture(autouse=True)
    def _databases(self, tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
        # A test may build more than one store, and each one starts empty.
        engines: list[Engine] = []

        def create() -> Engine:
            engines.append(open_database(tmp_path_factory.mktemp("graph")))
            return engines[-1]

        self.create: Callable[[], Engine] = create
        yield
        for engine in engines:
            engine.dispose()

    def build(self, graphs: Sequence[CaseGraph]) -> CaseGraphStore:
        engine = self.create()
        save(engine, *graphs)
        return SqlCaseGraphStore(engine)


@pytest.mark.parametrize("split", ["train", "selection"])
def test_corpus_answers_equal_the_reference_store(engine: Engine, split: str) -> None:
    check_corpus_answers(engine, split)


def check_corpus_answers(engine: Engine, split: str) -> None:
    contexts = list(corpus_contexts(split))
    graphs = [derive_case_graph(context) for context in contexts]
    save(engine, *graphs)
    sql, memory = SqlCaseGraphStore(engine), InMemoryCaseGraphStore(graphs)
    outcomes = set()
    kinds = [ALL_KINDS, frozenset({EdgeKind.ENCOUNTER, EdgeKind.RESULT})]
    for context, graph in zip(contexts, graphs, strict=True):
        request = graph.request.reference
        scope = CaseScope(context.scope, request.resource_id.replace(".", "_"), context.as_of)
        # One root of each type, because records of one type have the same relationships.
        roots = {edge.target.resource_type: edge.target for edge in graph.edges}
        roots |= {
            edge.source.reference.resource_type: edge.source.reference for edge in graph.edges
        }
        for root, allowed, direction, limits in itertools.product(
            roots.values(), kinds, Direction, [(1, 200), (6, 200), (6, 3)]
        ):
            query = TraversalQuery(root, allowed, direction, *limits)
            answer = outcome(sql, scope, query)
            assert answer == outcome(memory, scope, query)
            outcomes.add(answer if isinstance(answer, str) else "answer")
    assert outcomes == {"answer", "not_found", "traversal_limit"}


@settings(max_examples=60, deadline=None)
@given(
    links=st.lists(st.tuples(st.integers(0, 5), st.integers(0, 7)), max_size=14, unique=True),
    direction=st.sampled_from(Direction),
    depth=st.integers(1, 6),
    nodes=st.integers(1, 8),
)
def test_any_document_graph_gives_the_answer_of_the_reference_store(
    links: list[tuple[int, int]], direction: Direction, depth: int, nodes: int
) -> None:
    # Documents 6 and 7 are never held by the case, so links to them stay unresolved.
    documents = tuple(
        view(f"DocumentReference/d.{n}", *(f"DocumentReference/d.{b}" for a, b in links if a == n))
        for n in range(6)
    )
    graph = graph_of(documents=documents)
    engine = build_engine("sqlite+pysqlite:///:memory:")
    create_tables(engine)
    save(engine, graph)
    query = ask("DocumentReference/d.0", direction=direction, depth=depth, nodes=nodes)
    expected = outcome(InMemoryCaseGraphStore([graph]), SCOPE, query)
    assert outcome(SqlCaseGraphStore(engine), SCOPE, query) == expected
    engine.dispose()


@pytest.mark.security
@pytest.mark.parametrize("value", HOSTILE)
def test_hostile_scope_matches_nothing_and_changes_nothing(engine: Engine, value: str) -> None:
    save(engine, SMALL_GRAPH)
    before = stored(engine)
    store = SqlCaseGraphStore(engine)
    for field in ("tenant_id", "patient_id"):
        scope = replace(SCOPE, patient=replace(SCOPE.patient, **{field: value}))
        with pytest.raises(NotFoundError):
            store.traverse(scope, ask())
    actor = replace(SCOPE, patient=replace(SCOPE.patient, actor_id=value))
    assert store.traverse(actor, ask()) == store.traverse(SCOPE, ask())
    assert stored(engine) == before


@pytest.mark.security
@pytest.mark.parametrize("value", HOSTILE)
def test_hostile_text_in_a_record_is_only_data(engine: Engine, value: str) -> None:
    visit = replace(VISIT, pointer=replace(VISIT.pointer, source_system=value))
    save(engine, SMALL_GRAPH, graph_of(visit, scope=replace(SCOPE, as_of=LATER)))
    answer = SqlCaseGraphStore(engine).traverse(
        replace(SCOPE, as_of=LATER), ask("Encounter/visit.1")
    )
    assert answer.root == visit.pointer
    assert SqlCaseGraphStore(engine).traverse(SCOPE, ask("Encounter/visit.1")).root == VISIT.pointer


@pytest.mark.security
def test_id_that_differs_only_in_case_is_another_record(engine: Engine) -> None:
    save(engine, SMALL_GRAPH)
    with pytest.raises(NotFoundError):
        SqlCaseGraphStore(engine).traverse(SCOPE, ask("Encounter/VISIT.1"))


def test_rebuild_equals_the_first_build(engine: Engine) -> None:
    save(engine, SMALL_GRAPH)
    before = stored(engine)
    save(engine, replace(SMALL_GRAPH, edges=SMALL_GRAPH.edges[::-1]))
    assert stored(engine) == before


def test_rebuild_replaces_only_its_own_case_and_time(engine: Engine) -> None:
    others = [
        graph_of(PATIENT, VISIT, scope=replace(SCOPE, as_of=LATER)),
        graph_of(VISIT, request=view("ServiceRequest/request.2", "Encounter/visit.1")),
        *(derive_case_graph(context) for context in corpus_contexts("train")),
    ]
    save(engine, *others)
    untouched = stored(engine)
    save(engine, SMALL_GRAPH, graph_of(VISIT))

    query = ask(direction=Direction.OUTGOING)
    assert reached(SqlCaseGraphStore(engine).traverse(SCOPE, query)) == {
        "Patient/patient.1",
        "Encounter/visit.1",
        "Organization/clinic.1",
    }
    rows = stored(engine)
    assert set(untouched) < set(rows)
    assert len(rows) == len(untouched) + 1 + len(graph_of(VISIT).edges)


@pytest.mark.parametrize("statement", ["INSERT INTO case_graph", "INSERT INTO graph_edge"])
def test_failed_rebuild_leaves_the_old_graph(engine: Engine, statement: str) -> None:
    save(engine, SMALL_GRAPH)
    before = stored(engine)
    table = statement.split()[-1]
    with engine.begin() as connection:
        connection.execute(
            text(
                f"CREATE TRIGGER fail BEFORE INSERT ON {table}"
                " BEGIN SELECT RAISE(ABORT, 'disk is full'); END"
            )
        )
    with pytest.raises(UpstreamUnavailableError):
        save(engine, graph_of(VISIT))
    assert stored(engine) == before


@pytest.mark.security
def test_graph_of_another_patient_or_tenant_is_not_stored(engine: Engine) -> None:
    for scope in (
        FhirScope("builder", "tenant_two", "patient_1"),
        FhirScope("builder", "tenant_one", "patient_2"),
    ):
        with pytest.raises(NotFoundError):
            SqlCaseGraphWriter(engine).replace(scope, SMALL_GRAPH)
    assert stored(engine) == []


@pytest.mark.parametrize(
    "change",
    [
        {"kind": "performer"},
        {"kind": "invented"},
        {"source_sha256": "f" * 64},
        {"source_sha256": "short"},
        {"held_version": "9"},
        {"derivation_version": "other"},
    ],
)
def test_changed_edge_is_an_error_when_it_is_read(engine: Engine, change: dict[str, str]) -> None:
    save(engine, SMALL_GRAPH)
    edge = next(
        e for e in SMALL_GRAPH.edges if e.kind is EdgeKind.RESULT and e.source == REPORT.pointer
    )
    with engine.begin() as connection:
        connection.execute(
            update(graph_edge_table)
            .where(graph_edge_table.c.edge_id == edge.edge_id)
            .values(**change)
        )
    store = SqlCaseGraphStore(engine)
    with pytest.raises(UpstreamDataError):
        store.traverse(SCOPE, ask("DiagnosticReport/report.1"))
    # The same edge is not loaded by a question that cannot reach it.
    form = ask("DocumentReference/form.1", EdgeKind.RELATED_REQUEST)
    assert reached(store.traverse(SCOPE, form)) == {"ServiceRequest/request.1"}


def loaded(engine: Engine, query: TraversalQuery) -> set[str]:
    """Source and target of each edge the database hands over, before the walk filters them."""
    edge = graph_edge_table.c
    with engine.connect() as connection:
        rows = connection.execute(_within_reach(scope_key(SCOPE), query)).mappings().all()
    return {
        f"{row[edge.source_id]}>{row[edge.target_id]}"
        for row in rows
        if row[edge.edge_id] is not None
    }


def document(name: str, *targets: str) -> ResourceView:
    links = (t if t.startswith("Practitioner/") else f"DocumentReference/{t}" for t in targets)
    return view(f"DocumentReference/{name}", *links)


@pytest.mark.security
@pytest.mark.parametrize(
    ("root", "direction", "depth", "expected"),
    [
        # One level past the limit, to tell a complete answer from a cut one, and no further.
        ("a", Direction.OUTGOING, 1, {"a>b", "b>c"}),
        ("a", Direction.OUTGOING, 2, {"a>b", "b>c", "c>d"}),
        # Edges that touch the root are always loaded, because they give its origin.
        ("e", Direction.INCOMING, 1, {"d>e", "c>d", "e>f"}),
        # A version the case does not hold is not a root.
        ("a/_history/2", Direction.OUTGOING, 6, set()),
        # A link to a version that the case does not hold does not continue from the one it holds.
        ("old", Direction.OUTGOING, 6, {"old>a"}),
        # A later graph joins these two records. This one does not.
        ("x", Direction.OUTGOING, 6, {"x>x.1"}),
        # Two documents of the same practitioner.
        ("signed", Direction.BOTH, 6, {"signed>doctor"}),
    ],
)
def test_only_the_edges_within_reach_are_loaded(
    engine: Engine, root: str, direction: Direction, depth: int, expected: set[str]
) -> None:
    chain = [document(a, b) for a, b in itertools.pairwise("abcdef")]
    documents = (
        *chain,
        document("f"),
        document("old", "a/_history/2"),
        document("x", "x.1"),
        document("signed", "Practitioner/doctor"),
        document("other", "Practitioner/doctor"),
    )
    doctor = view("Practitioner/doctor")
    alone = view("ServiceRequest/request.1")
    later = replace(SCOPE, as_of=LATER)
    save(
        engine,
        graph_of(doctor, documents=documents, request=alone),
        graph_of(documents=(document("x", "a"), *chain), request=alone, scope=later),
    )
    query = ask(f"DocumentReference/{root}", direction=direction, depth=depth)
    assert loaded(engine, query) == expected


@pytest.mark.security
def test_same_id_in_another_type_is_another_record(engine: Engine) -> None:
    documents = (document("start", "twin"), document("twin"))
    report = view("DiagnosticReport/twin", "Observation/value.1")
    save(engine, graph_of(report, documents=documents, request=view("ServiceRequest/request.1")))
    for root in ("start", "twin"):
        query = ask(f"DocumentReference/{root}", direction=Direction.OUTGOING)
        assert loaded(engine, query) == {"start>twin"}


@pytest.mark.security
def test_a_shared_source_is_never_followed(engine: Engine) -> None:
    # No rule derives an edge from a practitioner today, so this one is built by hand.
    doctor = view("Practitioner/doctor.1")
    first = graph_of(doctor, documents=(FORM,))
    link = next(e for e in first.edges if e.kind is EdgeKind.DOCUMENT_PRACTITIONER)
    onward = replace(
        link,
        source=doctor.pointer,
        target=FhirReference.parse("Organization/clinic.1"),
        target_source=None,
        kind=EdgeKind.SERVICE_PROVIDER,
    )
    save(engine, replace(first, edges=(*first.edges, onward)))
    query = ask("DocumentReference/form.1", direction=Direction.OUTGOING, depth=6)
    assert "form.1>doctor.1" in loaded(engine, query)
    assert "doctor.1>clinic.1" not in loaded(engine, query)


def test_reading_takes_one_statement_and_writes_nothing(engine: Engine) -> None:
    save(engine, SMALL_GRAPH)
    statements: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda *args: statements.append(args[2]))
    SqlCaseGraphStore(engine).traverse(SCOPE, ask())
    assert len(statements) == 1
    assert "WITH RECURSIVE" in statements[0]
    assert not {"INSERT", "UPDATE", "DELETE"} & set(statements[0].upper().split())
    assert not hasattr(SqlCaseGraphStore, "replace")


def test_database_failure_carries_no_details(engine: Engine) -> None:
    save(engine, SMALL_GRAPH)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE graph_edge"))
    with pytest.raises(UpstreamUnavailableError) as caught:
        SqlCaseGraphStore(engine).traverse(SCOPE, ask())
    printed = "".join(traceback.format_exception(caught.value))
    assert "patient_1" not in printed
    assert "graph_edge" not in str(caught.value)
    assert "sqlalchemy.exc" not in printed


def test_case_without_edges_is_stored(engine: Engine) -> None:
    alone = view("ServiceRequest/request.1")
    save(engine, graph_of(request=alone))
    with engine.connect() as connection:
        count = select(func.count()).select_from(graph_edge_table)
        assert connection.execute(count).scalar_one() == 0
    assert SqlCaseGraphStore(engine).traverse(SCOPE, ask()).root == alone.pointer
