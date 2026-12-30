"""Typed application configuration via pydantic-settings with security invariants."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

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
    database_url: str = Field(default="sqlite+pysqlite:///:memory:")
    # Login of the role careevidence_dispatcher, for the command that needs both logins.
    outbox_database_url: str | None = Field(default=None)
    projection_backend: ProjectionBackend = Field(default=ProjectionBackend.POSTGRES)
    # It names the database and holds the login of the application, so it is a secret.
    mongo_url: SecretStr | None = Field(default=None)
    redis_url: str = Field(default="redis://127.0.0.1:6379/0")
    opensearch_url: str = Field(default="http://127.0.0.1:9200")
    fhir_base_url: str = Field(default="http://127.0.0.1:8080/fhir")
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
        if self.enable_dev_identity and (
            self.env in {Environment.STAGING, Environment.PUBLIC}
            or self.profile == ExecutionProfile.DEMO_FULL
        ):
            msg = (
                "CAREEVIDENCE_ENABLE_DEV_IDENTITY=true is forbidden in "
                "staging/public environments or demo-full profile."
            )
            raise ValueError(msg)
        return self
