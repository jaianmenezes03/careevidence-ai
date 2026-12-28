"""Strict loader for the versioned registry of fictional administrative policies."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field
from pydantic import ValidationError as PydanticValidationError

from careevidence.domain.errors import NotFoundError, ValidationError
from careevidence.domain.policy import (
    EvidenceKind,
    PolicyFamily,
    PolicyRequirement,
    PolicyRevision,
)


def _require_text(value: object) -> object:
    if not isinstance(value, str):
        raise ValueError("timestamps must be ISO 8601 text")
    return value


_Timestamp = Annotated[AwareDatetime, BeforeValidator(_require_text)]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _RequirementFile(_StrictModel):
    requirement_id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    description: str = Field(min_length=1)
    evidence_kind: EvidenceKind
    signature_required: bool = False
    max_age_days: int | None = None

    def to_domain(self) -> PolicyRequirement:
        return PolicyRequirement(
            requirement_id=self.requirement_id,
            description=self.description,
            evidence_kind=self.evidence_kind,
            signature_required=self.signature_required,
            max_age_days=self.max_age_days,
        )


class _RevisionFile(_StrictModel):
    revision: str = Field(min_length=1)
    effective_from: _Timestamp | None
    effective_to: _Timestamp | None
    requirements: tuple[_RequirementFile, ...]

    def to_domain(self) -> PolicyRevision:
        return PolicyRevision(
            revision=self.revision,
            effective_from=self.effective_from,
            effective_to=self.effective_to,
            requirements=tuple(r.to_domain() for r in self.requirements),
        )


class _PolicyFile(_StrictModel):
    schema_version: Literal[1]
    fictional: Literal[True]
    disclaimer: str = Field(min_length=1)
    policy_id: str = Field(pattern=r"^fictional-policy-[a-z0-9]+(-[a-z0-9]+)*$")
    title: str = Field(min_length=1)
    revisions: tuple[_RevisionFile, ...]

    def to_domain(self) -> PolicyFamily:
        return PolicyFamily(
            policy_id=self.policy_id,
            title=self.title,
            revisions=tuple(r.to_domain() for r in self.revisions),
        )


@dataclass(frozen=True, slots=True)
class PolicyRegistry:
    """Loaded policy families, sorted by ID, with a content checksum."""

    families: tuple[PolicyFamily, ...]
    sha256: str

    def get(self, policy_id: str) -> PolicyFamily:
        for family in self.families:
            if family.policy_id == policy_id:
                return family
        raise NotFoundError("Policy not found.")

    def resolve(self, policy_id: str, as_of: datetime) -> PolicyRevision | None:
        return self.get(policy_id).resolve(as_of)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def _load_family(path: Path) -> tuple[PolicyFamily, dict[str, Any]]:
    try:
        payload = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_reject_duplicate_keys
        )
        return _PolicyFile.model_validate(payload).to_domain(), payload
    except PydanticValidationError as exc:
        fields = sorted({".".join(str(part) for part in e["loc"]) for e in exc.errors()})
        raise ValidationError(f"Invalid policy file {path.name}: {', '.join(fields)}") from exc
    except ValueError as exc:
        raise ValidationError(f"Invalid policy file {path.name}: malformed JSON.") from exc


def load_policy_registry(directory: Path) -> PolicyRegistry:
    """Load every ``*.json`` policy in a directory, rejecting any invalid definition."""
    loaded = sorted(
        (_load_family(path) for path in directory.glob("*.json")),
        key=lambda item: item[0].policy_id,
    )
    if not loaded:
        raise ValidationError("Policy registry is empty.")
    ids = [family.policy_id for family, _ in loaded]
    if len(ids) != len(set(ids)):
        raise ValidationError("Policy IDs must be unique.")

    canonical = json.dumps(
        [payload for _, payload in loaded], sort_keys=True, separators=(",", ":")
    )
    return PolicyRegistry(
        families=tuple(family for family, _ in loaded),
        sha256=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    )
