"""The in-memory reference store, and the rules of the query and path values."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import pytest

from careevidence.agents.graph.memory import InMemoryCaseGraphStore
from careevidence.agents.graph.model import CaseGraph
from careevidence.agents.graph.ports import MAX_DEPTH, MAX_NODES, CaseGraphStore, GraphPath
from careevidence.domain.errors import ValidationError
from tests.agents.graph_store_contract import SCOPE, SMALL_GRAPH, GraphStoreContract, ask
from tests.agents.test_graph_derivation import AS_OF


class TestInMemoryStore(GraphStoreContract):
    def build(self, graphs: Sequence[CaseGraph]) -> CaseGraphStore:
        return InMemoryCaseGraphStore(graphs)


def test_store_refuses_two_graphs_for_one_case() -> None:
    with pytest.raises(ValidationError):
        InMemoryCaseGraphStore([SMALL_GRAPH, SMALL_GRAPH])


@pytest.mark.parametrize(
    "change",
    [
        {"kinds": frozenset()},
        {"max_depth": 0},
        {"max_depth": MAX_DEPTH + 1},
        {"max_nodes": 0},
        {"max_nodes": MAX_NODES + 1},
    ],
)
def test_query_without_bounds_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        replace(ask(), **change)


def test_scope_needs_a_time_zone_and_a_valid_request() -> None:
    with pytest.raises(ValidationError):
        replace(SCOPE, as_of=AS_OF.replace(tzinfo=None))
    with pytest.raises(ValidationError):
        replace(SCOPE, request_id="request/1")


def test_path_must_be_connected() -> None:
    answer = InMemoryCaseGraphStore([SMALL_GRAPH]).traverse(SCOPE, ask())
    chain = next(path.hops for path in answer.paths if len(path.hops) == 2)
    with pytest.raises(ValidationError):
        GraphPath(())
    with pytest.raises(ValidationError):
        GraphPath(chain[::-1])
