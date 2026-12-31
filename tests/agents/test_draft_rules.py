"""Rules of the draft, its review and its export (ADR-034)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from itertools import product
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from careevidence.domain.documents import NormalizedBox
from careevidence.domain.draft import (
    AppliedPolicy,
    Blocker,
    BlockerReason,
    CitationChecks,
    DocumentationDraft,
    RequirementResult,
    UnverifiedReason,
    acceptance_blockers,
)
from careevidence.domain.draft_output import to_draft_output
from careevidence.domain.entities import RequirementStatus, ReviewDecision, RunStatus
from careevidence.domain.errors import ValidationError
from careevidence.domain.evidence import EvidenceRef, FhirLocator, PageLocator, PolicyLocator
from careevidence.domain.fhir import FhirReference
from careevidence.domain.review import (
    MAX_CORRECTION_ROUNDS,
    REVIEW_PERIOD,
    Correction,
    CorrectionReason,
    DraftExport,
    DraftReview,
    InvalidTransitionError,
    PendingReview,
    ReviewRefusal,
    ReviewRefusedError,
    require_transition,
)
from careevidence.evaluation.contracts import Draft as EvaluatedDraft

SCHEMA = Path(__file__).parents[2] / "evals" / "schemas" / "draft_output.v1.json"
AS_OF = datetime(2026, 5, 14, 14, tzinfo=UTC)
OPENED = datetime(2026, 5, 15, 9, tzinfo=UTC)
PASSED = CitationChecks(locator_valid=True, scope_valid=True, applicability_valid=True)

QUOTE = "Fictional specialist consultation Alder"
PAGE = PageLocator(1, NormalizedBox(0.1, 0.1, 0.5, 0.2), QUOTE, 0, len(QUOTE), (0, 1))
FHIR = FhirLocator(FhirReference.parse("DocumentReference/form.a/_history/1"), "/status")
POLICY = PolicyLocator("fictional-policy-referral", "v2", "s1", AS_OF - timedelta(days=90))


def evidence(source: str = "doc_a", version: str = "1", **changes: object) -> EvidenceRef:
    ref = EvidenceRef("tenant_a", "patient_a", source, version, "a" * 64, FHIR)
    return replace(ref, **changes)  # type: ignore[arg-type]


def present(name: str = "signed-referral", *refs: EvidenceRef) -> RequirementResult:
    found = refs or (evidence(),)
    return RequirementResult(name, RequirementStatus.PRESENT, "Found.", found, PASSED)


def missing(name: str = "dated-report") -> RequirementResult:
    return RequirementResult(name, RequirementStatus.MISSING, "Not found.")


def contradictory(*refs: EvidenceRef) -> RequirementResult:
    return RequirementResult(
        "service", RequirementStatus.CONTRADICTORY, "Sources disagree.", refs, PASSED
    )


def unverified(*refs: EvidenceRef) -> RequirementResult:
    return RequirementResult(
        "order",
        RequirementStatus.UNVERIFIED,
        "Not checked.",
        refs,
        PASSED if refs else None,
        UnverifiedReason.SOURCE_FAILED,
    )


def draft(*results: RequirementResult, **changes: object) -> DocumentationDraft:
    fields: dict[str, object] = {
        "tenant_id": "tenant_a",
        "patient_id": "patient_a",
        "case_id": "case_a",
        "run_id": "run_a",
        "revision": 1,
        "as_of": AS_OF,
        "configuration_id": "config-1",
        "policy": AppliedPolicy("fictional-policy-referral", "v2"),
        "requirements": results or (present(),),
    }
    return DocumentationDraft(**(fields | changes))  # type: ignore[arg-type]


def abstained() -> DocumentationDraft:
    return draft(policy=None, requirements=())


def review(
    about: DocumentationDraft,
    decision: ReviewDecision = ReviewDecision.ACCEPT_DRAFT,
    **changes: object,
) -> DraftReview:
    correction = Correction("signed-referral", CorrectionReason.WRONG_CITATION, "Check page 2.")
    is_correction = decision is ReviewDecision.REQUEST_CORRECTION
    base = DraftReview(
        review_id="review_a",
        run_id=about.run_id,
        draft_revision=about.revision,
        draft_sha256=about.sha256,
        decision=decision,
        reviewer_id="user_a",
        decided_at=OPENED + timedelta(hours=1),
        corrections=(correction,) if is_correction else (),
        rejection_reason="Wrong." if decision is ReviewDecision.REJECT_DRAFT else None,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def pending(about: DocumentationDraft, **changes: object) -> PendingReview:
    base = PendingReview(about, RunStatus.AWAITING_REVIEW, OPENED, 0)
    return replace(base, **changes)  # type: ignore[arg-type]


class TestRequirementResult:
    @pytest.mark.parametrize("failed", ["locator_valid", "scope_valid", "applicability_valid"])
    @pytest.mark.parametrize("status", [RequirementStatus.PRESENT, RequirementStatus.CONTRADICTORY])
    def test_a_failed_check_supports_nothing(self, status: RequirementStatus, failed: str) -> None:
        checks = replace(PASSED, **{failed: False})
        with pytest.raises(ValidationError):
            RequirementResult("r", status, "s", (evidence("doc_a"), evidence("doc_b")), checks)

    def test_refuted_support_fails_and_unchecked_support_does_not(self) -> None:
        assert replace(present(), checks=replace(PASSED, supported=True))
        assert PASSED.passed
        with pytest.raises(ValidationError):
            replace(present(), checks=replace(PASSED, supported=False))

    def test_present_needs_evidence(self) -> None:
        with pytest.raises(ValidationError):
            RequirementResult("r", RequirementStatus.PRESENT, "s")

    def test_missing_has_no_evidence(self) -> None:
        with pytest.raises(ValidationError):
            replace(missing(), evidence=(evidence(),), checks=PASSED)

    def test_a_contradiction_needs_two_sources(self) -> None:
        assert contradictory(evidence("doc_a"), evidence("doc_b"))
        for refs in [
            (evidence("doc_a"),),
            (evidence("doc_a"), evidence("doc_a", version="2")),
            (evidence("doc_a"), evidence("doc_a", locator=PAGE)),
        ]:
            with pytest.raises(ValidationError, match="two sources"):
                contradictory(*refs)

    def test_only_unverified_has_a_reason_and_it_needs_one(self) -> None:
        assert unverified()
        assert unverified(evidence())
        with pytest.raises(ValidationError):
            replace(unverified(), unverified_reason=None)
        for result in (
            present(),
            missing(),
            contradictory(evidence("doc_a"), evidence("doc_b")),
        ):
            with pytest.raises(ValidationError):
                replace(result, unverified_reason=UnverifiedReason.SOURCE_FAILED)

    def test_checks_and_citations_come_together(self) -> None:
        with pytest.raises(ValidationError):
            replace(unverified(), checks=PASSED)
        with pytest.raises(ValidationError):
            replace(unverified(evidence()), checks=None)

    def test_evidence_is_not_repeated(self) -> None:
        with pytest.raises(ValidationError, match="repeated"):
            present("r", evidence(), evidence())

    @pytest.mark.parametrize("field", ["requirement_id", "summary"])
    def test_text_is_mandatory(self, field: str) -> None:
        with pytest.raises(ValidationError):
            replace(missing(), **{field: " "})  # type: ignore[arg-type]

    def test_the_summary_stays_out_of_logs(self) -> None:
        assert "Found." not in repr(present())


class TestDraft:
    def test_a_policy_gap_abstains_without_requirements(self) -> None:
        assert abstained().abstained
        assert not draft().abstained
        with pytest.raises(ValidationError):
            draft(policy=None)
        with pytest.raises(ValidationError):
            draft(requirements=())

    @pytest.mark.parametrize("owner", [{"tenant_id": "tenant_b"}, {"patient_id": "patient_b"}])
    def test_evidence_of_another_owner_is_refused(self, owner: dict[str, str]) -> None:
        with pytest.raises(ValidationError, match="another tenant or patient"):
            draft(present("r", evidence(**owner)))

    def test_requirements_are_not_repeated(self) -> None:
        with pytest.raises(ValidationError, match="unique"):
            draft(present(), present())

    @pytest.mark.parametrize(
        "change",
        [
            {"revision": 0},
            {"as_of": AS_OF.replace(tzinfo=None)},
            {"configuration_id": ""},
            {"run_id": "run/../a"},
            {"case_id": ""},
        ],
    )
    def test_invalid_fields_are_refused(self, change: dict[str, object]) -> None:
        with pytest.raises(ValidationError):
            draft(**change)

    def test_an_incomplete_policy_is_refused(self) -> None:
        for values in [("", "v2"), ("p", "")]:
            with pytest.raises(ValidationError):
                AppliedPolicy(*values)

    def test_every_part_changes_the_hash(self) -> None:
        weak = replace(unverified(evidence()), checks=replace(PASSED, supported=True))
        base = draft(present(), unverified(evidence()))
        others = [
            draft(present(), unverified(evidence()), **change)
            for change in (
                {"case_id": "case_b"},
                {"run_id": "run_b"},
                {"revision": 2},
                {"as_of": AS_OF + timedelta(seconds=1)},
                {"configuration_id": "config-2"},
                {"policy": AppliedPolicy("other", "v2")},
                {"policy": AppliedPolicy("fictional-policy-referral", "v3")},
            )
        ]
        others += [
            draft(unverified(evidence()), present()),
            draft(present()),
            draft(present("other"), unverified(evidence())),
            draft(replace(present(), summary="Other."), unverified(evidence())),
            draft(present("signed-referral", evidence(version="2")), unverified(evidence())),
            draft(present(), weak),
            draft(
                present(),
                replace(
                    unverified(evidence()), unverified_reason=UnverifiedReason.SOURCE_NOT_SEARCHED
                ),
            ),
        ]
        for name in ("locator_valid", "scope_valid", "applicability_valid"):
            checks = replace(PASSED, **{name: False})
            others.append(draft(present(), replace(unverified(evidence()), checks=checks)))
        for owner in ({"tenant_id": "tenant_b"}, {"patient_id": "patient_b"}):
            ref = evidence(**owner)
            others.append(draft(present("signed-referral", ref), unverified(ref), **owner))
        assert len({base.sha256, *(other.sha256 for other in others)}) == len(others) + 1

    def test_the_status_and_the_owner_change_the_hash_without_evidence(self) -> None:
        result = unverified()
        as_missing = replace(result, status=RequirementStatus.MISSING, unverified_reason=None)
        assert draft(result).sha256 != draft(as_missing).sha256
        assert abstained().sha256 != replace(abstained(), tenant_id="tenant_b").sha256
        assert abstained().sha256 != replace(abstained(), patient_id="patient_b").sha256

    def test_the_same_instant_gives_the_same_hash(self) -> None:
        local = AS_OF.astimezone(timezone(timedelta(hours=-3)))
        assert draft(as_of=local).sha256 == draft().sha256


class TestBlockers:
    def test_everything_that_is_not_present_blocks(self) -> None:
        both = contradictory(evidence("doc_a"), evidence("doc_b"))
        assert acceptance_blockers(draft(present(), missing(), both, unverified())) == (
            Blocker(BlockerReason.EVIDENCE_MISSING, "dated-report"),
            Blocker(BlockerReason.SOURCES_DISAGREE, "service"),
            Blocker(BlockerReason.NOT_VERIFIED, "order"),
        )

    def test_a_complete_draft_has_none_and_an_abstention_has_one(self) -> None:
        assert acceptance_blockers(draft()) == ()
        assert acceptance_blockers(abstained()) == (Blocker(BlockerReason.NO_APPLICABLE_POLICY),)


ALLOWED = {
    ("QUEUED", "RUNNING"),
    ("QUEUED", "CANCELLED"),
    ("QUEUED", "FAILED"),
    ("RUNNING", "AWAITING_REVIEW"),
    ("RUNNING", "CANCELLED"),
    ("RUNNING", "FAILED"),
    ("AWAITING_REVIEW", "RUNNING"),
    ("AWAITING_REVIEW", "FINALIZED"),
    ("AWAITING_REVIEW", "REJECTED"),
    ("AWAITING_REVIEW", "CANCELLED"),
    ("AWAITING_REVIEW", "FAILED"),
}


@pytest.mark.parametrize(("current", "target"), list(product(RunStatus, RunStatus)))
def test_every_pair_of_run_states(current: RunStatus, target: RunStatus) -> None:
    if (current.value, target.value) in ALLOWED:
        require_transition(current, target)
    else:
        with pytest.raises(InvalidTransitionError):
            require_transition(current, target)


class TestReview:
    @pytest.mark.parametrize(
        ("decision", "status"),
        [
            (ReviewDecision.ACCEPT_DRAFT, RunStatus.FINALIZED),
            (ReviewDecision.REQUEST_CORRECTION, RunStatus.RUNNING),
            (ReviewDecision.REJECT_DRAFT, RunStatus.REJECTED),
        ],
    )
    def test_each_decision_leads_to_one_status(
        self, decision: ReviewDecision, status: RunStatus
    ) -> None:
        current = draft()
        assert pending(current).decide(review(current, decision)) is status

    def refusal(self, waiting: PendingReview, decision: DraftReview) -> ReviewRefusal:
        with pytest.raises(ReviewRefusedError) as error:
            waiting.decide(decision)
        return error.value.reason

    @pytest.mark.parametrize("status", [s for s in RunStatus if s is not RunStatus.AWAITING_REVIEW])
    def test_only_a_waiting_run_takes_a_review(self, status: RunStatus) -> None:
        current = draft()
        found = self.refusal(pending(current, run_status=status), review(current))
        assert found is ReviewRefusal.NOT_AWAITING_REVIEW

    @pytest.mark.parametrize(
        "change", [{"draft_revision": 2}, {"draft_sha256": "b" * 64}, {"run_id": "run_b"}]
    )
    def test_a_decision_about_another_draft_is_stale(self, change: dict[str, object]) -> None:
        current = draft()
        found = self.refusal(pending(current), replace(review(current), **change))  # type: ignore[arg-type]
        assert found is ReviewRefusal.STALE_DRAFT

    def test_the_review_period_is_half_open(self) -> None:
        current = draft()
        end = OPENED + REVIEW_PERIOD
        for moment in (OPENED, end - timedelta(microseconds=1)):
            assert pending(current).decide(review(current, decided_at=moment))
        for moment in (OPENED - timedelta(microseconds=1), end):
            found = self.refusal(pending(current), review(current, decided_at=moment))
            assert found is ReviewRefusal.EXPIRED

    @pytest.mark.parametrize(
        "blocked",
        [draft(present(), missing()), draft(present(), unverified()), abstained()],
        ids=["missing", "unverified", "abstained"],
    )
    def test_a_blocked_draft_is_rejected_but_never_accepted(
        self, blocked: DocumentationDraft
    ) -> None:
        assert self.refusal(pending(blocked), review(blocked)) is ReviewRefusal.BLOCKED
        rejected = review(blocked, ReviewDecision.REJECT_DRAFT)
        assert pending(blocked).decide(rejected) is RunStatus.REJECTED

    def test_a_correction_names_a_requirement_of_the_draft(self) -> None:
        current = draft(present("other"))
        asked = review(current, ReviewDecision.REQUEST_CORRECTION)
        assert self.refusal(pending(current), asked) is ReviewRefusal.UNKNOWN_REQUIREMENT

    def test_correction_rounds_have_a_limit(self) -> None:
        current = draft()
        asked = review(current, ReviewDecision.REQUEST_CORRECTION)
        last = pending(current, correction_rounds=MAX_CORRECTION_ROUNDS - 1)
        assert last.decide(asked) is RunStatus.RUNNING
        over = pending(current, correction_rounds=MAX_CORRECTION_ROUNDS)
        assert self.refusal(over, asked) is ReviewRefusal.TOO_MANY_CORRECTIONS
        assert over.decide(review(current)) is RunStatus.FINALIZED

    @pytest.mark.parametrize(
        ("decision", "change"),
        [
            (ReviewDecision.REQUEST_CORRECTION, {"corrections": ()}),
            (ReviewDecision.REJECT_DRAFT, {"rejection_reason": None}),
            (ReviewDecision.REJECT_DRAFT, {"rejection_reason": " "}),
            (ReviewDecision.ACCEPT_DRAFT, {"rejection_reason": "Wrong."}),
            (ReviewDecision.ACCEPT_DRAFT, {"rejection_reason": " "}),
            (ReviewDecision.ACCEPT_DRAFT, {"decided_at": OPENED.replace(tzinfo=None)}),
            (ReviewDecision.ACCEPT_DRAFT, {"draft_sha256": "short"}),
            (ReviewDecision.ACCEPT_DRAFT, {"reviewer_id": ""}),
        ],
    )
    def test_an_incomplete_decision_is_refused(
        self, decision: ReviewDecision, change: dict[str, object]
    ) -> None:
        with pytest.raises(ValidationError):
            review(draft(), decision, **change)

    def test_an_acceptance_has_no_corrections(self) -> None:
        corrections = review(draft(), ReviewDecision.REQUEST_CORRECTION).corrections
        with pytest.raises(ValidationError):
            review(draft(), corrections=corrections)

    def test_a_correction_needs_text_and_keeps_it_out_of_logs(self) -> None:
        with pytest.raises(ValidationError):
            Correction("r", CorrectionReason.WRONG_STATUS, " ")
        assert "secret" not in repr(Correction("r", CorrectionReason.WRONG_STATUS, "secret"))

    @pytest.mark.parametrize(
        "change", [{"correction_rounds": -1}, {"opened_at": OPENED.replace(tzinfo=None)}]
    )
    def test_an_invalid_wait_is_refused(self, change: dict[str, object]) -> None:
        with pytest.raises(ValidationError):
            pending(draft(), **change)


class TestExport:
    LATER = OPENED + timedelta(hours=2)

    def test_the_accepted_draft_is_exported_with_the_synthetic_notice(self) -> None:
        current = draft()
        assert "Synthetic data only" in DraftExport(current, review(current), self.LATER).notice

    def test_nothing_else_is_exported(self) -> None:
        current, blocked = draft(), draft(missing())
        refused = [
            (current, review(current, ReviewDecision.REJECT_DRAFT), self.LATER),
            (current, review(current, ReviewDecision.REQUEST_CORRECTION), self.LATER),
            (draft(revision=2), review(current), self.LATER),
            (blocked, review(blocked), self.LATER),
            (current, review(current), OPENED),
            (current, review(current), self.LATER.replace(tzinfo=None)),
        ]
        for about, decision, moment in refused:
            with pytest.raises(ValidationError):
                DraftExport(about, decision, moment)


class TestDraftOutput:
    def valid(self, about: DocumentationDraft) -> EvaluatedDraft:
        text = json.dumps(to_draft_output(about))
        schema = json.loads(SCHEMA.read_text("utf-8"))
        Draft202012Validator(schema).validate(json.loads(text))
        return EvaluatedDraft.model_validate_json(text)

    def test_every_kind_of_evidence_follows_the_published_schema(self) -> None:
        refs = tuple(evidence(f"doc_{n}", locator=at) for n, at in enumerate((PAGE, FHIR, POLICY)))
        plain = evidence("doc_4", locator=replace(PAGE, cell=None))
        read = self.valid(
            draft(present("r", *refs), unverified(replace(refs[0]), plain), missing())
        )
        assert [(r.requirement_id, r.status.value) for r in read.requirements] == [
            ("r", "PRESENT"),
            ("order", "UNVERIFIED"),
            ("dated-report", "MISSING"),
        ]
        # The shared evidence is written once.
        assert [c.evidence_id for c in read.citations] == [r.evidence_id for r in (*refs, plain)]
        assert (read.policy_id, read.policy_revision) == ("fictional-policy-referral", "v2")
        assert read.answers

    def test_the_values_are_those_of_the_evidence(self) -> None:
        output = to_draft_output(draft(present("r", evidence(locator=PAGE))))
        assert output["citations"] == [
            {
                "evidence_id": evidence(locator=PAGE).evidence_id,
                "tenant_id": "tenant_a",
                "patient_id": "patient_a",
                "source_id": "doc_a",
                "source_version": "1",
                "source_sha256": "a" * 64,
                "location": {
                    "kind": "page",
                    "page": 1,
                    "box": [0.1, 0.1, 0.5, 0.2],
                    "quote": QUOTE,
                    "span_start": 0,
                    "span_end": len(QUOTE),
                    "cell": [0, 1],
                },
            }
        ]

    def test_an_abstention_makes_no_claim(self) -> None:
        read = self.valid(abstained())
        assert read.abstained
        assert not read.answers
        assert read.policy_id is None
        assert read.citations == ()
