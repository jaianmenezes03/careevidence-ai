"""Search a workflow history for what must never be in it."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from careevidence.ingestion.text_layer import read_text_layer
from careevidence.security.redaction import contains_secret_pattern

FHIR = Path("data/fixtures/h1/fhir")
_SHORTEST = 6  # a shorter piece of text could match an ID or a number by chance


def readable(history: str) -> str:
    """Return the history with its payloads decoded, because Temporal exports them in base64."""
    return "\n".join(_strings(json.loads(history)))


def _strings(node: Any, key: str = "") -> Iterator[str]:
    if isinstance(node, dict):
        for name, value in node.items():
            yield from _strings(value, name)
    elif isinstance(node, list):
        for item in node:
            yield from _strings(item, key)
    elif isinstance(node, str):
        yield base64.b64decode(node).decode() if key == "data" else node


def document_lines(content: bytes) -> set[str]:
    """Return every line of a PDF that says something. Real ones have spaces."""
    lines = {line.strip() for page in read_text_layer(content) for line in page.splitlines()}
    return {line for line in lines if len(line) >= _SHORTEST and " " in line}


def patient_names() -> set[str]:
    names: set[str] = set()
    for path in FHIR.glob("*/patient_*.json"):
        bundle = json.loads(path.read_text("utf-8"))
        for entry in bundle["entry"]:
            if entry["resource"]["resourceType"] == "Patient":
                for name in entry["resource"].get("name", []):
                    names |= {name["family"], *name["given"]}
    return names


def leaks(history: str, private: Iterable[str]) -> set[str]:
    """Return what the history reveals. Upper and lower case count as the same."""
    text = readable(history)
    found = {item for item in private if item.casefold() in text.casefold()}
    return found | ({"a secret pattern"} if contains_secret_pattern(text) else set())
