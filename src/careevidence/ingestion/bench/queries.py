"""Write the search questions of a requirement (section 4 of the case specification)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from careevidence.domain.errors import ValidationError
from careevidence.domain.policy import EvidenceKind, PolicyRequirement

# Several wordings, because a style may use one of these words in its signature line.
_PARAPHRASES: Mapping[EvidenceKind, tuple[str, ...]] = {
    EvidenceKind.REFERRAL: (
        "Has a physician agreed to pass this person on to the $team team?",
        "Who gave the go-ahead for seeing the $team team?",
        "Is there proof that somebody medical allowed the move to $team?",
    ),
    EvidenceKind.ORDER_FORM: (
        "Has a physician agreed that this person may have $team?",
        "Who gave the go-ahead for $team?",
        "Is there proof that somebody medical allowed $team?",
    ),
    EvidenceKind.CLINICAL_NOTE: (
        "When was this person last seen face to face?",
        "What was discussed the last time they came in?",
    ),
}
_WORD = re.compile(r"[^\W\d_]{4,}")
_STEM = 5


def describe(requirement: PolicyRequirement, service: str) -> str:
    """The main query: the text of the requirement and the service."""
    return f"{requirement.description} Requested service: {service}."


def identify(number: str) -> str:
    return f"Find the record with number {number}."


def paraphrase(kind: EvidenceKind, team: str, quotes: Iterable[str], names: Iterable[str]) -> str:
    """Ask the same without any content word of the quotes, except names."""
    allowed = _stems(" ".join((team, *names)))
    forbidden = _stems(" ".join(quotes)) - allowed
    for template in _PARAPHRASES[kind]:
        text = template.replace("$team", team)
        if not _stems(text) & forbidden:
            return text
    raise ValidationError("Every paraphrase repeats a word of its quote.")


def _stems(text: str) -> frozenset[str]:
    """Words of four letters or more, cut short so that 'signed' and 'signature' differ less."""
    return frozenset(word[:_STEM].lower() for word in _WORD.findall(text))
