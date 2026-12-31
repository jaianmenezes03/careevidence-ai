"""Typer CLI for deterministic fixture and corpus generation and configuration checks."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Annotated

import typer

from careevidence.adapters.config import Settings
from careevidence.adapters.db import UnsafeDatabaseRoleError
from careevidence.cli.documents import ingest_fixture_documents
from careevidence.cli.evidence import draw_stored_evidence
from careevidence.cli.projections import project_stored_documents
from careevidence.domain.errors import CareEvidenceError, ValidationError
from careevidence.ingestion.corpus import load_corpus
from careevidence.ingestion.dataset import build_dataset, render_dataset
from careevidence.ingestion.fhir_import import import_corpus, open_local_importer
from careevidence.ingestion.files import check_files, write_files
from careevidence.ingestion.fixtures import generate_h0_fixture
from careevidence.ingestion.manifest import MANIFEST_NAME, check_manifest, render_manifest
from careevidence.ingestion.validation import validate_dataset
from careevidence.telemetry.logging import configure_logging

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


@app.command("generate-documents")
def generate_documents(
    data_dir: Annotated[Path, typer.Option(help="Repository data directory.")] = Path("data"),
    check: Annotated[
        bool, typer.Option(help="Compare with the files on disk without writing.")
    ] = False,
) -> None:
    """Render the H2 documents, scans and hostile samples; needs the docgen group."""
    from careevidence.ingestion.document_set import build_document_set

    documents = build_document_set(data_dir)
    output = data_dir / "fixtures" / "h2"
    if check:
        check_files(documents.files, output)
    else:
        write_files(documents.files, output)
        (data_dir / MANIFEST_NAME).write_bytes(render_manifest(data_dir, {}))
    payload = {**documents.counts, "bytes": sum(map(len, documents.files.values()))}
    typer.echo(json.dumps({**payload, "written": not check}, sort_keys=True))


@app.command("generate-bench")
def generate_bench(
    data_dir: Annotated[Path, typer.Option(help="Repository data directory.")] = Path("data"),
    check: Annotated[
        bool, typer.Option(help="Compare with the files on disk without writing.")
    ] = False,
    output: Annotated[
        Path | None, typer.Option(help="Also write the whole bench to this directory.")
    ] = None,
) -> None:
    """Build CareEvidenceBench and audit it; needs the docgen group.

    The repository keeps the labels, the manifests and a sample. ``--output`` writes the records
    and pages too, with the labels beside them.
    """
    from careevidence.ingestion.bench.artifact import (
        VERSION,
        build_bench,
        render_artifact,
        render_content,
    )
    from careevidence.ingestion.bench.audit import compare_builds

    bench = build_bench(data_dir)
    content = render_content(bench)
    artifact = render_artifact(bench, content)
    directory = data_dir / "bench" / "artifact"
    if check:
        check_files(artifact, directory)
        check_manifest(data_dir)
    else:
        if changed := compare_builds(content, render_content(build_bench(data_dir))):
            raise ValidationError(f"Two builds differ, first in {changed[0].detail}.")
        write_files(artifact, directory)
        (data_dir / MANIFEST_NAME).write_bytes(render_manifest(data_dir, {}))
    if output is not None:
        labels = {path: data for path, data in artifact.items() if not path.startswith("sample/")}
        write_files({**content, **labels}, output)
    payload = {
        "version": VERSION,
        "cases_per_split": dict(Counter(b.case.split.value for b in bench.cases)),
        "content_files": len(content),
        "content_bytes": sum(map(len, content.values())),
        "corpus_sha256": bench.corpus.sha256,
        "committed_files": len(artifact),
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


@app.command("import-fhir")
def import_fhir(
    data_dir: Annotated[Path, typer.Option(help="Repository data directory.")] = Path("data"),
    wait_seconds: Annotated[
        float, typer.Option(min=0, help="How long to wait for the server to start.")
    ] = 120,
) -> None:
    """Import the validated corpus into the FHIR server on this machine."""
    try:
        if validate_dataset(data_dir).issues:
            raise ValidationError("The dataset has issues; run validate-dataset.")
        with open_local_importer(Settings().fhir_base_url) as client:
            client.wait_until_ready(seconds=wait_seconds)
            report = import_corpus(client, load_corpus(data_dir / "fixtures" / "h1" / "fhir"))
    except (CareEvidenceError, ValueError) as exc:
        typer.echo(json.dumps({"error": str(exc)}), err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps({"created": report.created, "unchanged": report.unchanged}))


@app.command("ingest-documents")
def ingest_documents(
    data_dir: Annotated[Path, typer.Option(help="Repository data directory.")] = Path("data"),
    patient: Annotated[
        list[str] | None, typer.Option(help="Only this patient. Repeat it for more than one.")
    ] = None,
) -> None:
    """Ingest the H2 documents; exit with 1 when any of them needs attention.

    It can be repeated: what is already done is not done again. The tenants must exist.
    """
    settings = Settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    try:
        summary = ingest_fixture_documents(settings, data_dir, patient or [])
    except (CareEvidenceError, UnsafeDatabaseRoleError) as exc:
        typer.echo(json.dumps({"error": str(exc)}), err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(summary, sort_keys=True))
    if summary["attention"] or summary["refused_listings"]:
        raise typer.Exit(code=1)


@app.command("project-documents")
def project_documents(
    reconcile: Annotated[
        bool, typer.Option(help="Also compare every document and write again what differs.")
    ] = False,
) -> None:
    """Apply the pending document events to the projection; exit with 1 when one is left out.

    It can be repeated. With --reconcile, an empty projection is built again in full.
    """
    settings = Settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    try:
        summary = project_stored_documents(settings, reconcile=reconcile)
    except (CareEvidenceError, UnsafeDatabaseRoleError) as exc:
        typer.echo(json.dumps({"error": str(exc)}), err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(summary, sort_keys=True))
    if summary["unreadable"] or summary["failed"] or summary.get("failed_checks"):
        raise typer.Exit(code=1)


@app.command("draw-evidence")
def draw_evidence(
    evidence_id: Annotated[str, typer.Argument(help="ID of a stored page citation.")],
    tenant: Annotated[str, typer.Option(help="Tenant of the patient.")],
    patient: Annotated[str, typer.Option(help="Patient of the citation.")],
    output: Annotated[Path, typer.Option(help="New PNG file. An existing one is not replaced.")],
) -> None:
    """Draw the cited box on the image of its page; needs the docgen group."""
    settings = Settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    try:
        page = draw_stored_evidence(settings, tenant, patient, evidence_id, output)
    except (CareEvidenceError, UnsafeDatabaseRoleError, FileExistsError) as exc:
        typer.echo(json.dumps({"error": str(exc)}), err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps({"evidence_id": evidence_id, "page": page}, sort_keys=True))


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
