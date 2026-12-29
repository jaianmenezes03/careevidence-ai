"""Case graphs in SQL: a bounded recursive read, and a rebuild in one transaction (ADR-032).

The queries filter by tenant and patient, and on PostgreSQL row-level security does it again.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import (
    CTE,
    ColumnElement,
    Engine,
    Select,
    Table,
    and_,
    delete,
    func,
    insert,
    literal,
    or_,
    select,
    union_all,
)
from sqlalchemy.exc import DBAPIError

from careevidence.adapters.db import case_graph_table, graph_edge_table, scoped_transaction
from careevidence.adapters.graph.rows import (
    Row,
    case_key,
    edge_to_row,
    graph_from_rows,
    graph_to_row,
    scope_key,
)
from careevidence.agents.graph.model import CaseGraph
from careevidence.agents.graph.ports import (
    SHARED_TYPES,
    CaseScope,
    Direction,
    Traversal,
    TraversalQuery,
)
from careevidence.agents.graph.traverse import traverse_graph
from careevidence.domain.errors import NotFoundError, UpstreamUnavailableError, ValidationError
from careevidence.domain.fhir import FhirReference, FhirScope

_edge = graph_edge_table.c

type _Record = tuple[ColumnElement[str], ColumnElement[str], ColumnElement[str]]


class SqlCaseGraphStore:
    """Implements ``CaseGraphStore``. The database selects the edges within reach, and the walk
    shared with the reference store picks the paths and applies the limits.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def traverse(self, scope: CaseScope, query: TraversalQuery) -> Traversal:
        # One statement, so a rebuild at the same moment cannot mix two versions of the graph.
        statement = _within_reach(scope_key(scope), query)
        try:
            with (
                _database_errors(),
                scoped_transaction(self._engine, scope.patient) as connection,
            ):
                rows = connection.execute(statement).all()
        except ValidationError:
            # An ID that no patient can have gets the answer of a patient who does not exist.
            raise NotFoundError from None
        if not rows:
            raise NotFoundError
        edges = [
            {column.name: row._mapping[column] for column in _edge}
            for row in rows
            if row._mapping[_edge.edge_id] is not None
        ]
        case = {column.name: rows[0]._mapping[column] for column in case_graph_table.c}
        return traverse_graph(graph_from_rows(scope, case, edges), query)


class SqlCaseGraphWriter:
    """Stores derived graphs. It is kept away from the tools, which only read."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def replace(self, scope: FhirScope, graph: CaseGraph) -> None:
        """Store the graph of one case and point in time in place of the earlier one, if any."""
        if not scope.owns(graph.tenant_id, graph.patient_id):
            raise NotFoundError
        key = case_key(graph)
        edges = [{**key, **edge_to_row(edge)} for edge in graph.edges]
        with _database_errors(), scoped_transaction(self._engine, scope) as connection:
            connection.execute(delete(graph_edge_table).where(_of_case(graph_edge_table, key)))
            connection.execute(delete(case_graph_table).where(_of_case(case_graph_table, key)))
            connection.execute(insert(case_graph_table).values(graph_to_row(graph)))
            if edges:
                connection.execute(insert(graph_edge_table), edges)


@contextmanager
def _database_errors() -> Iterator[None]:
    """Replace driver errors, which can quote stored rows."""
    try:
        yield
    except DBAPIError:
        raise UpstreamUnavailableError from None


def _of_case(table: Table, key: Row) -> ColumnElement[bool]:
    return and_(*(table.c[name] == value for name, value in key.items()))


def _within_reach(key: Row, query: TraversalQuery) -> Select[tuple[object, ...]]:
    """Select the case with the edges that touch the root or that the walk can follow.

    The case comes back without edges when it exists and nothing matches.
    """
    hop = _allowed_hops(key, query)
    reached = _reached_records(hop, query)
    followed = select(hop.c.edge_id).join(reached, _starts_at(hop, reached))
    wanted = and_(
        _of_case(graph_edge_table, key),
        or_(_touches(query.root), _edge.edge_id.in_(followed)),
    )
    return (
        select(case_graph_table, graph_edge_table)
        .select_from(case_graph_table.outerjoin(graph_edge_table, wanted))
        .where(_of_case(case_graph_table, key))
    )


def _allowed_hops(key: Row, query: TraversalQuery) -> CTE:
    """Each allowed edge once for each way it may be followed, without crossing shared records."""
    shared = sorted(kind.value for kind in SHARED_TYPES)
    allowed = and_(
        _of_case(graph_edge_table, key), _edge.kind.in_(sorted(k.value for k in query.kinds))
    )
    source = (_edge.source_type, _edge.source_id, _edge.source_version)
    known = func.coalesce(_edge.held_version, _edge.target_version)
    forward = _hops(source, (_edge.target_type, _edge.target_id, known)).where(
        allowed, _edge.source_type.not_in(shared)
    )
    # Without a held version the start is NULL, which equals nothing: nobody continues from it.
    backward = _hops((_edge.target_type, _edge.target_id, _edge.held_version), source).where(
        allowed, _edge.target_type.not_in(shared)
    )
    ways = {
        Direction.OUTGOING: [forward],
        Direction.INCOMING: [backward],
        Direction.BOTH: [forward, backward],
    }
    return union_all(*ways[query.direction]).cte("hop")


def _hops(start: _Record, end: _Record) -> Select[tuple[object, ...]]:
    names = ("type", "id", "version")
    return select(
        _edge.edge_id,
        *(column.label(f"start_{name}") for name, column in zip(names, start, strict=True)),
        *(column.label(f"end_{name}") for name, column in zip(names, end, strict=True)),
    )


def _reached_records(hop: CTE, query: TraversalQuery) -> CTE:
    """Records at each distance from the root, up to the maximum depth.

    ``UNION`` drops repeated pairs of record and distance, so cycles and equal routes add no work.
    Edges that leave the last level are still selected: they tell a complete answer from a cut one.
    """
    root = select(
        hop.c.start_type.label("type"),
        hop.c.start_id.label("id"),
        hop.c.start_version.label("version"),
        literal(0).label("distance"),
    ).where(_is_record(query.root, hop.c.start_type, hop.c.start_id, hop.c.start_version))
    reached = root.cte("reached", recursive=True)
    return reached.union(
        select(hop.c.end_type, hop.c.end_id, hop.c.end_version, reached.c.distance + 1)
        .join(reached, _starts_at(hop, reached))
        .where(reached.c.distance < query.max_depth)
    )


def _starts_at(hop: CTE, reached: CTE) -> ColumnElement[bool]:
    return and_(
        hop.c.start_type == reached.c.type,
        hop.c.start_id == reached.c.id,
        hop.c.start_version == reached.c.version,
    )


def _touches(root: FhirReference) -> ColumnElement[bool]:
    """Edges that hold the root as a record of the case, which gives its origin."""
    return or_(
        _is_record(root, _edge.source_type, _edge.source_id, _edge.source_version),
        and_(
            _edge.held_version.is_not(None),
            _is_record(root, _edge.target_type, _edge.target_id, _edge.held_version),
        ),
    )


def _is_record(
    wanted: FhirReference,
    type_: ColumnElement[str],
    id_: ColumnElement[str],
    version: ColumnElement[str],
) -> ColumnElement[bool]:
    same = and_(type_ == wanted.resource_type.value, id_ == wanted.resource_id)
    return same if wanted.version is None else and_(same, version == wanted.version)
