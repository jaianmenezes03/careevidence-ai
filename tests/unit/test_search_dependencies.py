"""Offline checks of the local search profile and of its optional packages (ADR-028, ADR-029)."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
PROJECT: dict[str, Any] = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
RUNTIMES = {"onnxruntime", "safetensors", "tokenizers", "torch", "transformers"}


def test_search_profile_starts_only_a_bounded_and_pinned_engine() -> None:
    services = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))["services"]
    assert [n for n, s in services.items() if "search" in s["profiles"]] == ["opensearch"]
    engine = services["opensearch"]
    assert "@sha256:" in engine["image"]
    assert engine["mem_limit"] == "1536m"
    assert "OPENSEARCH_JAVA_OPTS=-Xms512m -Xmx512m" in engine["environment"]


def test_model_runtimes_are_exact_and_never_installed_by_default() -> None:
    groups = PROJECT["dependency-groups"]
    pins = [*groups["search"], *groups["search-gpu"]]
    assert {pin.split("==")[0] for pin in pins} == RUNTIMES
    installed = str([PROJECT["project"]["dependencies"], groups["dev"], groups["docgen"]])
    assert not [name for name in RUNTIMES if name in installed]
    assert "include-group': 'search" not in installed


def test_only_the_gpu_package_comes_from_the_other_index() -> None:
    (index,) = PROJECT["tool"]["uv"]["index"]
    assert index["explicit"] is True
    assert PROJECT["tool"]["uv"]["sources"] == {
        "torch": {"index": index["name"], "group": "search-gpu"}
    }


def test_domain_and_application_may_not_import_a_model_runtime() -> None:
    guarded = {
        source
        for contract in PROJECT["tool"]["importlinter"]["contracts"]
        if set(contract.get("forbidden_modules", [])) >= RUNTIMES
        for source in contract["source_modules"]
    }
    assert guarded == {"careevidence.domain", "careevidence.application"}
