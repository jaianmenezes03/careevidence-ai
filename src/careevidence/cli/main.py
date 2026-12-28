"""Typer CLI for deterministic fixture and corpus generation and configuration checks."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Annotated

import typer

from careevidence.adapters.config import Settings
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.dataset import build_dataset, render_dataset
from careevidence.ingestion.files import check_files, write_files
from careevidence.ingestion.fixtures import generate_h0_fixture
from careevidence.ingestion.manifest import MANIFEST_NAME, render_manifest
from careevidence.ingestion.validation import validate_dataset

app = typer.Typer(help="CareEvidence AI operational CLI.")


@app.command("generate-fixture")
def generate_fixture(seed: int = typer.Option(202601, help="Deterministic fixture seed.")) -> None:
    """Generate the deterministic H0 synthetic fixture and print its manifest summary."""
    bundle = generate_h0_fixture(seed=seed)
    payload = {
        "seed": bundle.seed,
        "case_count": len(bundle.cases),
        "tenants": sorted({c.tenant_id for c in bundle.cases}),
        "sha256": bundle.sha256,
    }
    typer.echo(json.dumps(payload, sort_keys=True))


@app.command("generate-dataset")
def generate_dataset(
    data_dir: Annotated[Path, typer.Option(help="Repository data directory.")] = Path("data"),
    check: Annotated[
        bool, typer.Option(help="Compare with the files on disk without writing.")
    ] = False,
) -> None:
    """Build the H1 corpus, oracle, splits and manifest, audit them, and print a summary."""
    dataset = build_dataset(data_dir)
    rendered = render_dataset(dataset)
    output = data_dir / "fixtures" / "h1"
    manifest = render_manifest(
        data_dir, {f"fixtures/h1/{path}": content for path, content in rendered.items()}
    )
    manifest_path = data_dir / MANIFEST_NAME
    if check:
        check_files(rendered, output)
        if manifest_path.read_bytes() != manifest:
            raise ValidationError("The dataset manifest differs from a fresh build.")
    else:
        write_files(rendered, output)
        manifest_path.write_bytes(manifest)
    bundles = dataset.corpus.bundles
    logical = {(r["resourceType"], r["id"]) for b in bundles for r in b.resources}
    payload = {
        "files": len(rendered),
        "resources": dict(Counter(resource_type for resource_type, _ in logical)),
        "resource_versions": sum(len(b.resources) for b in bundles),
        "corpus_sha256": dataset.corpus.sha256,
        "cases_per_split": dict(Counter(c.split.value for c in dataset.cases)),
        "labels": dict(Counter(e.status.value for c in dataset.cases for e in c.expected)),
        "max_cross_split_similarity": round(dataset.audit.max_cross_split_similarity, 4),
        "written": not check,
    }
    typer.echo(json.dumps(payload, sort_keys=True))


@app.command("validate-dataset")
def validate_dataset_command(
    data_dir: Annotated[Path, typer.Option(help="Repository data directory.")] = Path("data"),
) -> None:
    """Validate the committed dataset; exit with 1 when anything is wrong."""
    try:
        report = validate_dataset(data_dir)
    except ValidationError as exc:
        typer.echo(json.dumps({"error": exc.message}))
        raise typer.Exit(code=1) from exc
    for issue in report.issues:
        typer.echo(f"{issue.kind.value}: {issue.location}: {issue.detail}", err=True)
    summary = {
        "files": report.files,
        "resource_versions": report.resource_versions,
        "cases": report.cases,
        "issues": len(report.issues),
    }
    typer.echo(json.dumps(summary, sort_keys=True))
    if report.issues:
        raise typer.Exit(code=1)


@app.command("check-config")
def check_config() -> None:
    """Validate and print non-sensitive runtime configuration metadata."""
    settings = Settings()
    typer.echo(
        json.dumps(
            {
                "env": settings.env.value,
                "profile": settings.profile.value,
                "dev_identity_enabled": settings.enable_dev_identity,
            },
            sort_keys=True,
        )
    )
