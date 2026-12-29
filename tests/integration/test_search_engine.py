"""The OpenSearch of the ``search`` profile is the measured one, with its limits.

An unreachable engine is a failure, never a skip. Run it with ``uv run poe search-up`` and
``uv run poe test-search``. The behavior of the search adapter is tested in ``tests/retrieval``.
"""

from __future__ import annotations

import os
import subprocess
from typing import Any

import httpx
import pytest

pytestmark = pytest.mark.integration

URL = f"http://127.0.0.1:{os.environ.get('OPENSEARCH_PORT', '9200')}"
MIB = 1024 * 1024


def _get(path: str) -> Any:
    return httpx.get(f"{URL}/{path}", timeout=10).raise_for_status().json()


def _node(path: str) -> Any:
    (node,) = _get(path)["nodes"].values()
    return node


def test_the_engine_is_the_measured_version_with_vector_search() -> None:
    assert _get("")["version"]["number"] == "2.18.0"
    plugins = {plugin["component"] for plugin in _get("_cat/plugins?format=json")}
    assert "opensearch-knn" in plugins
    assert "opensearch-security" in plugins  # present and turned off, so only localhost is safe


def test_heap_and_container_memory_are_limited() -> None:
    assert _node("_nodes/jvm")["jvm"]["mem"]["heap_max_in_bytes"] == 512 * MIB
    # Read from the kernel, because the engine does not report the limit on every host.
    command = ["docker", "compose", "--profile", "search", "exec", "-T", "opensearch"]
    command += ["cat", "/sys/fs/cgroup/memory.max"]
    limit = subprocess.run(command, capture_output=True, text=True, check=True).stdout  # noqa: S603
    assert int(limit) == 1536 * MIB
