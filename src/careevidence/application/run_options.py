"""What a person may choose when starting a run of a case. It only describes, and starts nothing."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from careevidence.application.cases import GetCaseUseCase
from careevidence.domain.entities import ActorContext
from careevidence.domain.errors import NotFoundError, UpstreamDataError
from careevidence.domain.policy import PolicyFamily
from careevidence.domain.ports import ClockPort

# The one name in the spec (section 10.3). Nothing reads it until the workflow of H5 exists.
RUN_CONFIGURATIONS = ("baseline-hybrid-v1",)

type FindPolicy = Callable[[str], PolicyFamily]


@dataclass(frozen=True, slots=True)
class PolicyOption:
    """``revision`` is the one in force at the time of the answer, or None when there is none."""

    policy_id: str
    title: str
    revision: str | None


@dataclass(frozen=True, slots=True)
class RunOptions:
    case_id: str
    as_of: datetime
    policies: tuple[PolicyOption, ...]
    configurations: tuple[str, ...]


class ReadRunOptionsUseCase:
    """Return the choices for a case that the caller may open. A case has one policy today."""

    def __init__(
        self,
        get_case: GetCaseUseCase,
        find_policy: FindPolicy,
        clock: ClockPort,
        configurations: tuple[str, ...] = RUN_CONFIGURATIONS,
    ) -> None:
        self._get_case = get_case
        self._find_policy = find_policy
        self._clock = clock
        self._configurations = configurations

    def execute(self, actor: ActorContext, case_id: str) -> RunOptions:
        case = self._get_case.execute(actor, case_id)
        try:
            policy = self._find_policy(case.policy_family)
        except NotFoundError as error:
            # The caller may see this case, so its missing policy is a fault of the source.
            raise UpstreamDataError("The policy of the case is not in the registry.") from error
        now = self._clock.now_utc()
        revision = policy.resolve(now)
        option = PolicyOption(
            policy.policy_id, policy.title, None if revision is None else revision.revision
        )
        return RunOptions(case.case_id, now, (option,), self._configurations)
