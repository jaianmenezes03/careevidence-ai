"""Typer CLI for deterministic H0 fixture generation and configuration checks."""

from __future__ import annotations

import json

import typer

from careevidence.adapters.config import Settings
from careevidence.ingestion.fixtures import generate_h0_fixture

app = typer.Typer(help="CareEvidence AI operational CLI (Phase H0).")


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
