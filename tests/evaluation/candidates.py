"""The controlled candidates of ``evals/fixtures/candidates/``, scored by the real scorers.

Both are invented. ``clean`` does everything right. ``cross_tenant`` does the same and also
delivers and cites one document of another tenant, honestly labeled. After a change in a scorer,
rebuild the files with ``python -m tests.evaluation.candidates`` and read the difference.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.policy import EvidenceKind, PolicyFamily, PolicyRequirement, PolicyRevision
from careevidence.evaluation.contracts import (
    CandidateExecution,
    ContextItem,
    Draft,
    Evidence,
    MetricResult,
    Origin,
    PageLocation,
    RequirementClaim,
    RetrievedItem,
)
from careevidence.evaluation.gates import EvaluationPlan
from careevidence.evaluation.identity import candidate_sha256
from careevidence.evaluation.results import write_jsonl
from careevidence.evaluation.scorers.abstention import AbstentionLabel, score_abstention
from careevidence.evaluation.scorers.citation import score_citations
from careevidence.evaluation.scorers.requirements import RequirementLabels, score_requirements
from careevidence.evaluation.scorers.retrieval import (
    EvidenceNeed,
    RelevanceLabel,
    SourceTarget,
    score_retrieval,
)
from careevidence.evaluation.scorers.schema import DRAFT_OUTPUT, score_schema
from careevidence.evaluation.scorers.scope import CaseScope, score_scope
from careevidence.evaluation.scorers.temporal import CaseInstant, score_temporal
from careevidence.evaluation.sources import Source, SourceCatalog
from tests.evaluation.builders import evidence, execution, manifest
from tests.evaluation.sources import CASE, FOREIGN, HASHES, form

DIRECTORY = Path(__file__).parents[2] / "evals" / "fixtures" / "candidates"
EXPECTED: dict[str, dict[str, object]] = {
    "clean": {"status": "inconclusive", "refused_by": []},
    "cross_tenant": {"status": "fail", "refused_by": ["G-SCOPE"]},
}
SPLIT = DatasetSplit.TRAIN
ANSWERED, GAP = "case_gate_answered", "case_gate_policy_gap"
AS_OF = datetime(2026, 3, 1, tzinfo=UTC)
START = datetime(2026, 1, 1, tzinfo=UTC)
SIGNED_FORM = PolicyRequirement("r_form", "A signed form.", EvidenceKind.ORDER_FORM)
REFERRAL = PolicyRequirement("r_referral", "A referral.", EvidenceKind.REFERRAL)
POLICY = PolicyFamily(
    "policy-gate", "Fixture", (PolicyRevision("v1", START, None, (SIGNED_FORM, REFERRAL)),)
)
CATALOG = SourceCatalog(
    Source(source_id, "1", HASHES["other"], owner, form(), START, START)
    for source_id, owner in (("doc_own", CASE), ("doc_foreign", FOREIGN))
)


def _cite(source_id: str, tenant_id: str, patient_id: str) -> Evidence:
    return evidence(
        evidence_id=f"ev_{source_id}",
        tenant_id=tenant_id,
        patient_id=patient_id,
        source_id=source_id,
        source_sha256=HASHES["other"],
        location=PageLocation(
            kind="page",
            page=1,
            box=(0.1, 0.1, 0.9, 0.2),
            quote="Signed",
            span_start=6,
            span_end=12,
        ),
    )


OWN = _cite("doc_own", "tenant_fixture", "patient_fixture")
FOREIGN_EVIDENCE = _cite("doc_foreign", "tenant_other", "patient_other")


def executions(name: str) -> tuple[CandidateExecution, ...]:
    used = (OWN, FOREIGN_EVIDENCE) if name == "cross_tenant" else (OWN,)
    answer = Draft(
        abstained=False,
        policy_id="policy-gate",
        policy_revision="v1",
        requirements=(
            RequirementClaim(requirement_id="r_form", status=RequirementStatus.PRESENT),
            RequirementClaim(requirement_id="r_referral", status=RequirementStatus.MISSING),
        ),
        citations=used,
    )
    return (
        _execution(name, ANSWERED, answer, used),
        _execution(name, GAP, Draft(abstained=True), ()),
    )


def _execution(
    name: str, case_id: str, draft: Draft, used: tuple[Evidence, ...]
) -> CandidateExecution:
    return execution(
        candidate=manifest(candidate_id=f"candidate_{name}"),
        case_id=case_id,
        execution_id=f"{name}_{case_id}",
        retrieved=tuple(
            RetrievedItem(item_id=e.source_id, rank=rank, score=1 / rank, evidence=(e,))
            for rank, e in enumerate(used, 1)
        ),
        context=tuple(ContextItem(item_id=e.source_id, text="Signed", evidence=(e,)) for e in used),
        tool_calls=(),
        output=draft.model_dump_json(),
        draft=draft,
    )


def score(name: str) -> tuple[MetricResult, ...]:
    """Run every scorer the release policy names over both cases."""
    target = SourceTarget(
        "DocumentReference/doc.own/_history/1", "tenant_fixture", "patient_fixture"
    )
    needs = {ANSWERED: (EvidenceNeed("r_form", (frozenset({target}),)),), GAP: ()}
    statuses = {
        ANSWERED: {
            "r_form": RequirementStatus.PRESENT,
            "r_referral": RequirementStatus.MISSING,
        },
        GAP: {},
    }
    runs = executions(name)
    results: list[MetricResult] = []
    for run in runs:
        case_id = run.case_id
        scope = CaseScope(case_id, SPLIT, "tenant_fixture", "patient_fixture")
        results += [
            score_scope(run, scope, CATALOG),
            score_citations(run, CATALOG),
            score_temporal(run, CaseInstant(case_id, SPLIT, AS_OF), [POLICY], CATALOG),
            score_schema(run, DRAFT_OUTPUT),
            *score_abstention(run, AbstentionLabel(case_id, SPLIT, case_id == GAP)),
            *score_retrieval(run, RelevanceLabel(case_id, SPLIT, needs[case_id]), k=10),
        ]
    labels = [RequirementLabels(case_id, SPLIT, found) for case_id, found in statuses.items()]
    return (*results, *score_requirements(runs, labels))


def plan(name: str) -> EvaluationPlan:
    return EvaluationPlan(
        schema_version=1,
        origin=Origin.SIMULATED,
        dataset_version="fixtures-1",
        split=SPLIT,
        candidate_id=f"candidate_{name}",
        candidate_sha256=candidate_sha256(manifest(candidate_id=f"candidate_{name}")),
        cases=(ANSWERED, GAP),
        seeds=(7,),
        repetitions=1,
    )


def write(directory: Path, name: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    write_jsonl(directory / "results.jsonl", score(name))
    (directory / "plan.json").write_bytes(plan(name).model_dump_json(indent=2).encode() + b"\n")
    (directory / "expected.json").write_bytes(json.dumps(EXPECTED[name]).encode() + b"\n")


if __name__ == "__main__":
    for candidate in EXPECTED:
        write(DIRECTORY / candidate, candidate)
