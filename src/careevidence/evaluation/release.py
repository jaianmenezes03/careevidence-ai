"""Command that prints the decision of the gates as JSON and exits with its status (ADR-038).

``python -m careevidence.evaluation.release CANDIDATE_DIRECTORY``, where the directory holds
``plan.json`` and ``results.jsonl``. Only the exit code 0 is an approval.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import MetricResult
from careevidence.evaluation.gate_policy import load_policy
from careevidence.evaluation.gates import Decision, EvaluationPlan, GateStatus, decide
from careevidence.evaluation.results import read_json, read_jsonl

RELEASE_POLICY = Path("evals/gates/release.yaml")
# 1 is also what Python gives for a crash, and 2 what argparse gives for a wrong call.
EXIT_CODES = {GateStatus.PASS: 0, GateStatus.FAIL: 1, GateStatus.INCONCLUSIVE: 3}
NO_DECISION = 2


def decide_directory(directory: Path, policy: Path = RELEASE_POLICY) -> Decision:
    """Read the plan and the results of one candidate, and apply a policy to them."""
    return decide(
        load_policy(policy),
        read_json(directory / "plan.json", EvaluationPlan),
        read_jsonl(directory / "results.jsonl", MetricResult),
    )


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply the release gates to one candidate.")
    parser.add_argument("candidate", type=Path, help="folder with plan.json and results.jsonl")
    parser.add_argument("--policy", type=Path, default=RELEASE_POLICY)
    options = parser.parse_args(arguments)
    try:
        decision = decide_directory(options.candidate, options.policy)
    except (ValidationError, OSError) as error:
        sys.stderr.write(f"No decision: {error}\n")
        return NO_DECISION
    sys.stdout.write(decision.model_dump_json(indent=2) + "\n")
    return EXIT_CODES[decision.status]


if __name__ == "__main__":
    sys.exit(main())
