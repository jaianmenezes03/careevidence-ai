"""Check that the release gates still refuse the controlled bad candidates (ADR-038).

``python -m careevidence.evaluation.smoke`` proves the gate, not a candidate: its exit code 0
says that every simulated candidate got the decision written beside it, and approves nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import Name, Record
from careevidence.evaluation.gates import GateStatus
from careevidence.evaluation.release import RELEASE_POLICY, decide_directory
from careevidence.evaluation.results import read_json

CANDIDATES = Path("evals/fixtures/candidates")


class ExpectedDecision(Record):
    """What the gates must say about one controlled candidate."""

    status: GateStatus
    refused_by: tuple[Name, ...]


def run(candidates: Path = CANDIDATES, policy: Path = RELEASE_POLICY) -> bool:
    """Decide every controlled candidate and say whether all decisions are the expected ones."""
    folders = sorted(path for path in candidates.iterdir() if path.is_dir())
    refused = 0
    as_expected = True
    for folder in folders:
        expected = read_json(folder / "expected.json", ExpectedDecision)
        decision = decide_directory(folder, policy)
        found = ExpectedDecision(status=decision.status, refused_by=decision.refused_by)
        verdict = "as expected" if found == expected else f"EXPECTED {_describe(expected)}"
        sys.stdout.write(f"{folder.name}: {_describe(found)}, {verdict}\n")
        refused += found.status is GateStatus.FAIL
        as_expected &= found == expected
    if not refused:
        raise ValidationError("No controlled candidate was refused, so the gate is not proven.")
    return as_expected


def _describe(decision: ExpectedDecision) -> str:
    return " ".join((decision.status.value, *decision.refused_by))


def main() -> int:
    try:
        as_expected = run()
    except (ValidationError, OSError) as error:
        sys.stderr.write(f"Gate smoke stopped: {error}\n")
        return 2
    sys.stdout.write("This checks the gate itself. No candidate was approved.\n")
    return 0 if as_expected else 1


if __name__ == "__main__":
    sys.exit(main())
