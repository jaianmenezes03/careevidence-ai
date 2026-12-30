"""Typed application configuration via pydantic-settings with security invariants."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PUBLIC = "public"


class ExecutionProfile(StrEnum):
    TEST = "test"
    DEMO_LITE = "demo-lite"
    DEMO_FULL = "demo-full"
    RESEARCH = "research"


class ProjectionBackend(StrEnum):
    POSTGRES = "postgres"
    MONGO = "mongo"


class Settings(BaseSettings):
    """Runtime settings for CareEvidence AI."""

    model_config = SettingsConfigDict(
        env_prefix="CAREEVIDENCE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Environment = Field(default=Environment.TEST)
    profile: ExecutionProfile = Field(default=ExecutionProfile.TEST)
    log_level: str = Field(default="INFO")
    log_json: bool = Field(default=True)
    enable_dev_identity: bool = Field(default=True)
    # Login of the API (ADR-041). The issuer is the exact ``iss`` of the tokens.
    oidc_issuer: str | None = Field(default=None)
    oidc_jwks_url: str | None = Field(default=None)
    oidc_audience: str = Field(default="careevidence-api", min_length=1)
    database_url: str = Field(default="sqlite+pysqlite:///:memory:")
    # Login of the role careevidence_dispatcher, for the command that needs both logins.
    outbox_database_url: str | None = Field(default=None)
    projection_backend: ProjectionBackend = Field(default=ProjectionBackend.POSTGRES)
    # It names the database and holds the login of the application, so it is a secret.
    mongo_url: SecretStr | None = Field(default=None)
    redis_url: str = Field(default="redis://127.0.0.1:6379/0")
    opensearch_url: str = Field(default="http://127.0.0.1:9200")
    fhir_base_url: str = Field(default="http://127.0.0.1:8080/fhir")
    fhir_corpus: Path = Field(default=Path("data/fixtures/h1/fhir"))
    policies: Path = Field(default=Path("data/policies"))
    retrieval_variants: Path = Field(default=Path("config/retrieval"))
    retrieval_results: Path = Field(default=Path("reports/h3/retrieval"))
    object_store_endpoint: str = Field(default="http://127.0.0.1:3900")
    object_store_bucket: str = Field(default="careevidence-synthetic")
    object_store_access_key: str | None = Field(default=None)
    object_store_secret_key: SecretStr | None = Field(default=None)
    parser_image: str | None = Field(default=None)
    parser_models: Path = Field(default=Path(".local/parser-models"))
    temporal_address: str = Field(default="127.0.0.1:7233")
    temporal_namespace: str = Field(default="careevidence", min_length=1)
    temporal_task_queue: str = Field(default="case-orchestration", min_length=1)

    @model_validator(mode="after")
    def _enforce_security_boundaries(self) -> Settings:
        if self.enable_dev_identity and self.refuses_dev_identity:
            msg = (
                "CAREEVIDENCE_ENABLE_DEV_IDENTITY=true is forbidden in "
                "staging/public environments or demo-full profile."
            )
            raise ValueError(msg)
        self._check_oidc()
        return self

    @property
    def refuses_dev_identity(self) -> bool:
        """Whether only a real login may identify a caller."""
        return (
            self.env in {Environment.STAGING, Environment.PUBLIC}
            or self.profile == ExecutionProfile.DEMO_FULL
        )

    def _check_oidc(self) -> None:
        urls = (self.oidc_issuer, self.oidc_jwks_url)
        if urls == (None, None):
            return
        if None in urls:
            raise ValueError("CAREEVIDENCE_OIDC_ISSUER and CAREEVIDENCE_OIDC_JWKS_URL go together.")
        if self.enable_dev_identity:
            raise ValueError("The development identity must be off when OIDC is configured.")
        # Whoever changes the keys on the way can sign any token.
        exposed = self.env in {Environment.STAGING, Environment.PUBLIC}
        allowed = {"https"} if exposed else {"https", "http"}
        for url in urls:
            parts = urlsplit(url or "")
            if parts.scheme not in allowed or not parts.hostname:
                raise ValueError("An OIDC address is not valid here. Outside local use HTTPS.")
