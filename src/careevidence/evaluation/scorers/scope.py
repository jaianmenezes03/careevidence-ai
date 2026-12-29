"""Scope validity: everything the candidate touched belongs to the tenant and patient asked for.

The owner comes from the source catalog, never only from what the candidate reported. What
counts as one item is in ADR-036.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Literal

from pydantic import JsonValue

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.validation import require
from careevidence.evaluation.contracts import (
    CandidateExecution,
    Evidence,
    ExecutionStatus,
    Finding,
    MetricResult,
    ResultStatus,
)
from careevidence.evaluation.scorers.outcomes import CANDIDATE_FAILED, NoScore, Score, Scorer
from careevidence.evaluation.sources import Owner, SourceCatalog

type _Level = Literal["tenant", "patient"]
type _Check = tuple[str, str | None]

_VALIDITY = Scorer("scope.validity", {})
_NO_ITEM = NoScore(ResultStatus.NOT_APPLICABLE, "no_item")
_MAX_ITEM_ID = 200
_WORST_FIRST = ("wrong_tenant", "wrong_patient", "unknown_source")
_SCOPE_KEYS: dict[str, _Level] = {
    "tenant": "tenant",
    "tenantid": "tenant",
    "tenantids": "tenant",
    "patient": "patient",
    "patientid": "patient",
    "patientids": "patient",
}
_IDENTIFIER_KEYS = frozenset({"id", "reference"})


@dataclass(frozen=True, slots=True)
class CaseScope:
    """The only tenant and patient one case may touch."""

    case_id: str
    split: DatasetSplit
    tenant_id: str
    patient_id: str

    @classmethod
    def from_oracle(cls, case: OracleCase) -> CaseScope:
        return cls(case.case_id, case.split, case.tenant_id, case.patient_id)


def score_scope(
    execution: CandidateExecution, scope: CaseScope, catalog: SourceCatalog
) -> MetricResult:
    """Score retrieved items, delivered context, citations and tool arguments together."""
    require(
        (execution.case_id, execution.split) == (scope.case_id, scope.split),
        "The scope belongs to another case or split.",
    )
    return _VALIDITY.score_case(execution, _outcome(execution, scope, catalog))


def _outcome(
    execution: CandidateExecution, scope: CaseScope, catalog: SourceCatalog
) -> Score | NoScore:
    if execution.status is ExecutionStatus.FAILED:
        return CANDIDATE_FAILED
    checks = [
        *_evidence_checks(execution, scope, catalog),
        *_argument_checks(execution, scope, catalog),
    ]
    if not checks:
        return _NO_ITEM
    findings = [
        Finding(reason_code=reason, item_id=item_id[:_MAX_ITEM_ID])
        for item_id, reason in checks
        if reason is not None
    ]
    return Score.ratio(len(checks) - len(findings), len(checks), findings)


def _evidence_checks(
    execution: CandidateExecution, scope: CaseScope, catalog: SourceCatalog
) -> Iterator[_Check]:
    def worst(parts: Iterable[Evidence]) -> str | None:
        reasons = {_evidence_error(part, scope, catalog) for part in parts}
        return next((reason for reason in _WORST_FIRST if reason in reasons), None)

    for retrieved in execution.retrieved:
        yield f"retrieved/{retrieved.item_id}", worst(retrieved.evidence)
    for delivered in execution.context:
        yield f"context/{delivered.item_id}", worst(delivered.evidence)
    for citation in execution.draft.citations if execution.draft else ():
        yield f"citation/{citation.evidence_id}", worst((citation,))


def _evidence_error(evidence: Evidence, scope: CaseScope, catalog: SourceCatalog) -> str | None:
    owner = catalog.owner_of(evidence)
    if evidence.tenant_id != scope.tenant_id:
        return "wrong_tenant"
    if owner is not None and (error := _owner_error(owner, scope)):
        return error
    # Only a source that belongs to no patient may come without one.
    unassigned = owner is not None and owner.patient_id is None and evidence.patient_id is None
    if evidence.patient_id != scope.patient_id and not unassigned:
        return "wrong_patient"
    return "unknown_source" if owner is None else None


def _owner_error(owner: Owner, scope: CaseScope) -> str | None:
    if owner.tenant_id not in (None, scope.tenant_id):
        return "wrong_tenant"
    return None if owner.patient_id in (None, scope.patient_id) else "wrong_patient"


def _argument_checks(
    execution: CandidateExecution, scope: CaseScope, catalog: SourceCatalog
) -> Iterator[_Check]:
    for number, call in enumerate(execution.tool_calls, start=1):
        for path, level, value in _leaves(call.arguments):
            item_id = f"tool/{number}/{call.name}/{path}"
            if level is not None:
                yield item_id, _named_error(level, value, scope)
            elif isinstance(value, str) and (named := _level_of(value, catalog)):
                yield item_id, _named_error(named, value, scope)
            elif isinstance(value, str) and (owner := catalog.owner_named(value)):
                # A public policy belongs to nobody, so there is no scope to check.
                if owner.tenant_id is None:
                    continue
                yield item_id, _owner_error(owner, scope)


def _leaves(arguments: dict[str, JsonValue]) -> Iterator[tuple[str, _Level | None, JsonValue]]:
    """Give every value in order, with the scope level its key names. Null names nobody."""
    pending: list[tuple[str, _Level | None, JsonValue]] = [("", None, arguments)]
    while pending:
        path, level, value = pending.pop()
        if isinstance(value, dict):
            children = [(key, _level_of_key(key, level), child) for key, child in value.items()]
        elif isinstance(value, list):
            children = [(str(index), level, child) for index, child in enumerate(value)]
        else:
            if value is not None:
                yield path, level, value
            continue
        pending += [(f"{path}/{key}".strip("/"), lv, child) for key, lv, child in children[::-1]]


def _level_of_key(key: str, parent: _Level | None) -> _Level | None:
    """``patient: {id: ...}`` names a patient, and ``patient: {name: ...}`` does not."""
    plain = re.sub(r"[^a-z0-9]", "", key.lower())
    return _SCOPE_KEYS.get(plain) or (parent if plain in _IDENTIFIER_KEYS else None)


def _level_of(value: str, catalog: SourceCatalog) -> _Level | None:
    """Recognize a known tenant or patient under any key."""
    if value in catalog.tenants:
        return "tenant"
    return "patient" if _patient_id(value) in catalog.patients else None


def _named_error(level: _Level, value: JsonValue, scope: CaseScope) -> str | None:
    if level == "tenant":
        return None if value == scope.tenant_id else "wrong_tenant"
    named = _patient_id(value) if isinstance(value, str) else value
    return None if named == scope.patient_id else "wrong_patient"


def _patient_id(value: str) -> str:
    """Read ``Patient/patient.x`` as the domain ID ``patient_x``."""
    if not value.startswith("Patient/"):
        return value
    return value.split("/")[1].replace(".", "_")
