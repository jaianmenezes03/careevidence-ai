"""Export the record schemas and the metric catalog to ``evals/schemas/``."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import CandidateExecution, MetricResult
from careevidence.evaluation.metrics import CATALOG, MetricCatalog
from careevidence.evaluation.scorers.schema import DRAFT_OUTPUT

CATALOG_FILE = "metric_catalog.json"
_DEFAULT_DIRECTORY = Path("evals/schemas")


def _render(value: object) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def render_schemas(catalog: MetricCatalog = CATALOG) -> dict[str, bytes]:
    """Render every file, keyed by name."""
    return {
        "candidate_execution.v1.json": _render(CandidateExecution.model_json_schema()),
        f"{DRAFT_OUTPUT.name}.v{DRAFT_OUTPUT.version}.json": _render(DRAFT_OUTPUT.content),
        "metric_result.v1.json": _render(MetricResult.model_json_schema()),
        CATALOG_FILE: _render({"metrics": [asdict(d) for d in catalog.definitions]}),
    }


def export_schemas(directory: Path, catalog: MetricCatalog = CATALOG) -> None:
    """Write every file, unless a metric version already published would change."""
    files = render_schemas(catalog)
    published = directory / CATALOG_FILE
    if published.exists():
        current = json.loads(files[CATALOG_FILE])["metrics"]
        for entry in json.loads(published.read_bytes())["metrics"]:
            if entry not in current:
                raise ValidationError(
                    f"{entry['metric_id']} version {entry['version']} is published. "
                    "Keep it and add a new version."
                )
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (directory / name).write_bytes(content)


if __name__ == "__main__":
    export_schemas(_DEFAULT_DIRECTORY)
