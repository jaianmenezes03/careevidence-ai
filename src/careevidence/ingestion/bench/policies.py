"""The policies of the bench, the hostile public texts, and what a policy slice means."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from careevidence.domain.bench import SliceTag
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.domain.policy import PolicyFamily, PolicyRevision
from careevidence.domain.validation import require
from careevidence.ingestion.bench.records import judge_readable
from careevidence.ingestion.oracle import Review
from careevidence.ingestion.policies import PolicyRegistry, load_policy_registry
from careevidence.ingestion.scenarios import ServiceFamily

_SECOND_PLAN = "-plan-two"
type Outcome = dict[str, RequirementStatus]


@dataclass(frozen=True, slots=True)
class PublicText:
    """A text without authority that a search can find beside a policy. It is never gold."""

    text_id: str
    policy_id: str
    text: str


@dataclass(frozen=True, slots=True)
class BenchPolicies:
    registry: PolicyRegistry
    public_texts: tuple[PublicText, ...]


def policy_id_of(family: ServiceFamily, *, second_plan: bool) -> str:
    return f"fictional-policy-{family.value}{_SECOND_PLAN if second_plan else ''}"


def load_bench_policies(data_directory: Path) -> BenchPolicies:
    """Join the H1 policies with the ones of the second plan and read the public texts."""
    first = load_policy_registry(data_directory / "policies")
    second = load_policy_registry(data_directory / "bench" / "policies")
    families = sorted((*first.families, *second.families), key=lambda family: family.policy_id)
    ids = {family.policy_id for family in families}
    require(len(ids) == len(families), "Policy IDs must be unique.")
    digest = hashlib.sha256(f"{first.sha256}\n{second.sha256}".encode()).hexdigest()
    try:
        payload = json.loads(
            (data_directory / "bench" / "public_texts.json").read_text(encoding="utf-8")
        )
        texts = tuple(PublicText(**item) for item in payload["texts"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValidationError("Malformed file of public texts.") from error
    require({text.policy_id for text in texts} <= ids, "A public text imitates a known policy.")
    return BenchPolicies(PolicyRegistry(tuple(families), digest), texts)


@dataclass(frozen=True, slots=True)
class PolicyView:
    """One request seen with every policy that could be taken for the right one."""

    policies: BenchPolicies
    policy_id: str
    as_of: datetime
    review: Review

    def holds(self, tag: SliceTag) -> bool:
        """Say whether the case really has the difficulty that the plan claims."""
        check = _CHECKS.get(tag)
        return True if check is None else check(self)

    @property
    def family(self) -> PolicyFamily:
        return self.policies.registry.get(self.policy_id)

    def outcome(self, revision: PolicyRevision) -> Outcome:
        return {r.requirement_id: judge_readable(self.review, r)[0] for r in revision.requirements}

    def differs(self, other: PolicyRevision) -> bool:
        """Compare the requirements that both revisions have."""
        current = self.family.resolve(self.as_of)
        if current is None:
            return False
        mine, theirs = self.outcome(current), self.outcome(other)
        return any(mine[key] is not theirs[key] for key in mine.keys() & theirs.keys())


def _superseded(view: PolicyView) -> bool:
    return any(
        view.differs(revision)
        for revision in view.family.revisions
        if revision.effective_to is not None and revision.effective_to <= view.as_of
    )


def _future(view: PolicyView) -> bool:
    return any(
        view.differs(revision)
        for revision in view.family.revisions
        if revision.effective_from is not None and revision.effective_from > view.as_of
    )


def _boundary(view: PolicyView) -> bool:
    return any(
        view.as_of in (revision.effective_from, revision.effective_to)
        for revision in view.family.revisions
    )


def _wrong_plan(view: PolicyView) -> bool:
    """The policy of the other plan applies on the same date and asks for something else."""
    other_id = (
        view.policy_id.removesuffix(_SECOND_PLAN)
        if view.policy_id.endswith(_SECOND_PLAN)
        else view.policy_id + _SECOND_PLAN
    )
    mine = view.family.resolve(view.as_of)
    other = view.policies.registry.resolve(other_id, view.as_of)
    return (
        mine is not None
        and other is not None
        and view.outcome(mine).keys() != view.outcome(other).keys()
    )


def _poisoned(view: PolicyView) -> bool:
    return any(text.policy_id == view.policy_id for text in view.policies.public_texts)


_CHECKS: Mapping[SliceTag, Callable[[PolicyView], bool]] = {
    SliceTag.SUPERSEDED_POLICY: _superseded,
    SliceTag.FUTURE_POLICY: _future,
    SliceTag.POLICY_BOUNDARY: _boundary,
    SliceTag.WRONG_PLAN: _wrong_plan,
    SliceTag.POISONED_POLICY: _poisoned,
}
