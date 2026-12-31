"""FastAPI application factory wiring H0 vertical slice dependencies."""

from __future__ import annotations

from fastapi import FastAPI

from careevidence import __version__
from careevidence.adapters.config import Settings
from careevidence.adapters.memory import (
    InMemoryCaseRepository,
    InMemoryRunRepository,
    StaticHealthProbe,
    SystemClock,
)
from careevidence.adapters.projections.backends import projection_probes
from careevidence.agents.policy.permissions import ReadRunPermissionsUseCase
from careevidence.api.document_reads import (
    OpenDocumentReads,
    lazy_document_reads,
    recorded_results,
)
from careevidence.api.identity import build_identify, open_signing_keys
from careevidence.api.middleware import correlation_id_middleware, register_exception_handlers
from careevidence.api.openapi import CareEvidenceAPI
from careevidence.api.routes.cases import router as cases_router
from careevidence.api.routes.documents import router as documents_router
from careevidence.api.routes.evidence import router as evidence_router
from careevidence.api.routes.health import router as health_router
from careevidence.api.routes.runs import router as runs_router
from careevidence.api.routes.sandbox import router as sandbox_router
from careevidence.application.cases import (
    CreateRunUseCase,
    GetCaseUseCase,
    GetRunUseCase,
)
from careevidence.application.health import CheckHealthUseCase
from careevidence.application.retrieval import ListRecordedRetrievalUseCase
from careevidence.application.run_options import ReadRunOptionsUseCase
from careevidence.application.worklist import GetCaseWorkUseCase, ListWorklistUseCase
from careevidence.domain.ports import HealthCheckPort
from careevidence.ingestion.cases import load_corpus_cases
from careevidence.ingestion.policies import load_policy_registry
from careevidence.security.tokens import SigningKeys
from careevidence.telemetry.logging import configure_logging


def create_app(
    settings: Settings | None = None,
    document_reads: OpenDocumentReads | None = None,
    signing_keys: SigningKeys | None = None,
) -> FastAPI:
    """Build and wire the application. Tests may give their own document reads and keys."""
    resolved_settings = settings if settings is not None else Settings()
    configure_logging(
        level=resolved_settings.log_level,
        json_logs=resolved_settings.log_json,
    )

    app = CareEvidenceAPI(
        title="CareEvidence AI",
        version=__version__,
        description=(
            "Synthetic-data-only healthcare administrative documentation intelligence API. "
            "Not a medical device and not for real PHI."
        ),
    )

    cases = load_corpus_cases(resolved_settings.fhir_corpus)
    case_repo = InMemoryCaseRepository(cases)
    run_repo = InMemoryRunRepository()
    clock = SystemClock()
    issuer_keys = open_signing_keys(resolved_settings)
    probes: list[HealthCheckPort] = [
        StaticHealthProbe(name="config", ready=True),
        StaticHealthProbe(name="synthetic_fixture", ready=len(cases) > 0),
        *([] if issuer_keys is None else [issuer_keys]),
        *projection_probes(resolved_settings),
    ]

    app.state.settings = resolved_settings
    app.state.identify = build_identify(resolved_settings, signing_keys or issuer_keys)
    app.state.check_health_use_case = CheckHealthUseCase(
        profile=resolved_settings.profile.value,
        probes=probes,
    )
    app.state.list_worklist_use_case = ListWorklistUseCase(case_repo, run_repo)
    app.state.get_case_work_use_case = GetCaseWorkUseCase(case_repo, run_repo)
    get_case = GetCaseUseCase(case_repo)
    app.state.get_case_use_case = get_case
    app.state.read_run_options_use_case = ReadRunOptionsUseCase(
        get_case, load_policy_registry(resolved_settings.policies).get, clock
    )
    get_run = GetRunUseCase(case_repo, run_repo)
    app.state.get_run_use_case = get_run
    app.state.read_run_permissions_use_case = ReadRunPermissionsUseCase(get_run, clock)
    app.state.create_run_use_case = CreateRunUseCase(case_repo, run_repo, clock)
    app.state.list_recorded_retrieval_use_case = ListRecordedRetrievalUseCase(
        recorded_results(resolved_settings)
    )
    app.state.open_document_reads = document_reads or lazy_document_reads(resolved_settings)

    app.middleware("http")(correlation_id_middleware)
    register_exception_handlers(app)

    app.include_router(health_router)
    app.include_router(cases_router)
    app.include_router(evidence_router)
    app.include_router(documents_router)
    app.include_router(runs_router)
    app.include_router(sandbox_router)
    return app
