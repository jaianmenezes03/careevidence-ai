"""Deduplicated results of one origin, and strict JSON files."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean

from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from careevidence.domain.errors import ValidationError
from careevidence.domain.validation import require
from careevidence.evaluation.contracts import CaseSubject, MetricResult, ResultStatus
from careevidence.evaluation.identity import result_key
from careevidence.evaluation.strict_json import parse_strict

_RETRIABLE = frozenset({ResultStatus.ERROR, ResultStatus.SKIPPED})
_OUTCOME_FIELDS = (
    "split",
    "status",
    "value",
    "reason_code",
    "numerator",
    "denominator",
    "findings",
)
# What two candidates must share before their scores can be compared.
MEASUREMENT_FIELDS = (
    "dataset_version",
    "split",
    "metric_id",
    "metric_version",
    "scorer_engine",
    "scorer_version",
    "scorer_config_sha256",
    "judge_model_revision",
    "judge_prompt_sha256",
)
CANDIDATE_FIELDS = ("candidate_id", "candidate_sha256")


class ResultSet:
    """Scores without duplicates. Simulated and measured results never share a set."""

    def __init__(self, results: Iterable[MetricResult] = ()) -> None:
        self._by_key: dict[str, MetricResult] = {}
        for result in results:
            self.add(result)

    def __iter__(self) -> Iterator[MetricResult]:
        return iter(self._by_key.values())

    def __len__(self) -> int:
        return len(self._by_key)

    def add(self, result: MetricResult) -> bool:
        """Store a result and say whether the set changed.

        An error or a skip is not a score, so a retry can complete it, in any order of
        arrival. Two different scores under one key are a conflict and never an overwrite.
        """
        first = next(iter(self), None)
        if first is not None and first.origin is not result.origin:
            raise ValidationError("A result set cannot mix records of different origin.")
        key = result_key(result)
        known = self._by_key.get(key)
        if known is None or (known.status in _RETRIABLE and result.status not in _RETRIABLE):
            self._by_key[key] = result
            return True
        if result.status in _RETRIABLE or _outcome(known) == _outcome(result):
            return False
        raise ValidationError(f"Results conflict for metric {result.metric_id}, key {key[:12]}.")

    def status_counts(self) -> dict[ResultStatus, int]:
        """Count every status, including the ones that did not happen."""
        found = Counter(result.status for result in self)
        return {status: found[status] for status in ResultStatus}


@dataclass(frozen=True, slots=True)
class CaseMean:
    """Mean of the scores of one metric, and how many results of each status it saw."""

    value: float | None
    status_counts: Mapping[ResultStatus, int]


def case_scores(results: Iterable[MetricResult]) -> ResultSet:
    """Accept only results of single cases that share metric, scorer, candidate and split.

    They are either all of whole cases or all of single queries, of which a case can have many.
    """
    unique = ResultSet(results)
    cases = [
        (r.subject, r.seed, r.repetition) for r in unique if isinstance(r.subject, CaseSubject)
    ]
    require(bool(cases) and len(cases) == len(unique), "Results of single cases are needed.")
    same = MEASUREMENT_FIELDS + CANDIDATE_FIELDS
    require(
        len({tuple(getattr(r, name) for name in same) for r in unique}) == 1,
        "Results of different metrics, scorers, candidates or splits cannot be averaged.",
    )
    require(
        len({subject.query_id is None for subject, _, _ in cases}) == 1,
        "Results of whole cases and of single queries cannot be averaged together.",
    )
    require(
        len({(s.case_id, s.query_id, seed, repetition) for s, seed, repetition in cases})
        == len(cases),
        "A case or a query has two results for the same seed and repetition.",
    )
    return unique


def case_mean(results: Iterable[MetricResult]) -> CaseMean:
    """Average one metric of one candidate over its cases, or over its queries.

    Only scores enter the mean. Cases without an answer, errors and skips are counted beside
    it, so read both together. MRR is this mean over ``retrieval.reciprocal_rank``.
    """
    unique = case_scores(results)
    values = [r.value for r in unique if r.value is not None]
    return CaseMean(sum(values) / len(values) if values else None, unique.status_counts())


def mean_by_case(values: Iterable[tuple[str, str | None, float]]) -> dict[str, float]:
    """Average ``(case, query, value)`` of many runs into queries, and those into cases.

    No number of runs or queries gives extra weight. Without queries, the runs go straight
    into their case.
    """
    by_query: dict[tuple[str, str | None], list[float]] = defaultdict(list)
    for case_id, query_id, value in values:
        by_query[case_id, query_id].append(value)
    by_case: dict[str, list[float]] = defaultdict(list)
    for (case_id, _), found in by_query.items():
        by_case[case_id].append(fmean(found))
    return {case_id: fmean(found) for case_id, found in by_case.items()}


def _outcome(result: MetricResult) -> tuple[object, ...]:
    return tuple(getattr(result, name) for name in _OUTCOME_FIELDS)


def write_jsonl(path: Path, records: Iterable[BaseModel]) -> None:
    """Write one record per line."""
    path.write_bytes(b"".join(r.model_dump_json().encode() + b"\n" for r in records))


def read_jsonl[R: BaseModel](path: Path, record: type[R]) -> tuple[R, ...]:
    """Read every record, or fail with the number of the first bad line."""
    *lines, rest = path.read_bytes().split(b"\n")
    if rest:
        raise ValidationError("The last line of the file is truncated.")
    return tuple(_parse(line, number, record) for number, line in enumerate(lines, start=1))


def read_json[R: BaseModel](path: Path, record: type[R]) -> R:
    """Read a file that holds one record."""
    return _parse(path.read_bytes(), 1, record)


def _parse[R: BaseModel](text: bytes, number: int, record: type[R]) -> R:
    try:
        # Pydantic keeps the last of two equal keys, so the text is checked first.
        parse_strict(text)
        return record.model_validate_json(text)
    except (PydanticValidationError, ValueError, RecursionError):
        raise ValidationError(f"Invalid {record.__name__} on line {number}.") from None
