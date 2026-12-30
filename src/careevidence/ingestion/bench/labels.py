"""Write and read the label files of CareEvidenceBench, one JSON object per line.

A file is also a version 2 oracle, so ``parse_oracle`` reads the part that every scorer needs.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from careevidence.domain.bench import (
    AbstentionReason,
    BenchCase,
    BenchQuery,
    CellRange,
    ChartSize,
    DecidingFact,
    Distractor,
    EvidenceLabel,
    QueryChannel,
    QueryWording,
    QuestionKind,
    Quote,
    QuotePlace,
    RequirementLabel,
    SliceTag,
    SourceTable,
)
from careevidence.domain.documents import NormalizedBox
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirReference
from careevidence.ingestion.oracle import oracle_from_payload, oracle_payload

type _Json = dict[str, Any]


def render_labels(cases: Iterable[BenchCase]) -> bytes:
    """Return the bytes of one split. The same cases always give the same bytes."""
    return "".join(_line(case) for case in cases).encode("utf-8")


def parse_labels(content: bytes) -> tuple[BenchCase, ...]:
    """Read a split back. A file that would not be written the same way is refused.

    That covers unknown and missing fields and another order, without a rule for each one. Types
    are checked apart, because Python says that ``1 == True`` and ``61 == 61.0``.
    """
    try:
        cases = tuple(_from_json(json.loads(line)) for line in content.decode("utf-8").splitlines())
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise ValidationError("Malformed label file.") from error
    if not cases or render_labels(cases) != content:
        raise ValidationError("The label file is not in its canonical form.")
    return cases


def render_tables(tables: Iterable[SourceTable]) -> bytes:
    """Return one JSON object per table, with the place of every cell in the source text."""
    return "".join(
        json.dumps(
            {
                "reference": str(table.reference),
                "file": table.file,
                "cells": [
                    {
                        "row": cell.row,
                        "column": cell.column,
                        "text": cell.text,
                        "start": cell.start,
                        "end": cell.end,
                    }
                    for cell in table.cells
                ],
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        + "\n"
        for table in tables
    ).encode("utf-8")


def parse_tables(content: bytes) -> tuple[SourceTable, ...]:
    """Read the tables back, with the same rules as the labels."""
    try:
        tables = tuple(
            SourceTable(
                FhirReference.parse(_typed(item["reference"], str)),
                _typed(item["file"], str),
                tuple(
                    CellRange(
                        _typed(cell["row"], int),
                        _typed(cell["column"], int),
                        _typed(cell["text"], str),
                        _typed(cell["start"], int),
                        _typed(cell["end"], int),
                    )
                    for cell in item["cells"]
                ),
            )
            for item in map(json.loads, content.decode("utf-8").splitlines())
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValidationError("Malformed table file.") from error
    if not tables or render_tables(tables) != content:
        raise ValidationError("The table file is not in its canonical form.")
    return tables


def _line(case: BenchCase) -> str:
    return json.dumps(_to_json(case), sort_keys=True, ensure_ascii=False) + "\n"


def _to_json(bench: BenchCase) -> _Json:
    payload = oracle_payload(bench.case)
    labels = {label.requirement_id: label for label in bench.requirements}
    evidence = {label.gold.evidence_id: label for label in bench.evidence}
    for requirement in payload["expected_requirements"]:
        label = labels[requirement["requirement_id"]]
        requirement["alternatives"] = [list(group) for group in label.alternatives]
        requirement["cause"] = label.cause
        for item in requirement["gold_evidence"]:
            found = evidence[item["evidence_id"]]
            item["source_sha256"] = found.source_sha256
            item["quotes"] = [_quote_to_json(quote) for quote in found.quotes]
    return payload | {
        "schema_version": 2,
        "must_abstain": bench.case.must_abstain,
        "cluster_id": bench.cluster_id,
        "question_kind": bench.question_kind,
        "abstention_reason": bench.abstention_reason,
        "queries": [
            {
                "query_id": query.query_id,
                "requirement_id": query.requirement_id,
                "text": query.text,
                "wording": query.wording,
                "channel": query.channel,
                "answerable": query.answerable,
            }
            for query in bench.queries
        ],
        "distractors": [
            {
                "reference": str(item.reference),
                "kind": item.kind,
                "requirement_id": item.requirement_id,
            }
            for item in bench.distractors
        ],
        "chart_chunks": {
            "count": bench.chart.chunks,
            "splitter_version": bench.chart.splitter_version,
        },
    }


def _quote_to_json(quote: Quote) -> _Json:
    """``start`` and ``end`` are the first range, and ``repeats`` has the others."""
    (start, end), *repeats = quote.ranges
    return {
        "fact": quote.fact,
        "text": quote.text,
        "start": start,
        "end": end,
        "repeats": [list(item) for item in repeats],
        "places": [
            {
                "file": place.file,
                "page": place.page,
                "box": list(place.box.as_tuple()),
                "cell": None if place.cell is None else list(place.cell),
            }
            for place in quote.places
        ],
    }


def _typed[T](value: object, kind: type[T]) -> T:
    """Return the value only if it is exactly of this type, so ``True`` is not a number."""
    if type(value) is not kind:
        raise TypeError(f"Expected {kind.__name__}.")
    return value


def _from_json(payload: _Json) -> BenchCase:
    case = oracle_from_payload(payload)
    reason = payload["abstention_reason"]
    items = [
        item
        for requirement in payload["expected_requirements"]
        for item in requirement["gold_evidence"]
    ]
    gold = [item for requirement in case.expected for item in requirement.gold_evidence]
    return BenchCase(
        case=case,
        cluster_id=payload["cluster_id"],
        question_kind=QuestionKind(payload["question_kind"]),
        abstention_reason=None if reason is None else AbstentionReason(reason),
        requirements=tuple(_requirement(item) for item in payload["expected_requirements"]),
        evidence=tuple(
            EvidenceLabel(found, item["source_sha256"], tuple(map(_quote, item["quotes"])))
            for found, item in zip(gold, items, strict=True)
        ),
        queries=tuple(map(_query, payload["queries"])),
        distractors=tuple(
            Distractor(
                FhirReference.parse(_typed(item["reference"], str)),
                SliceTag(item["kind"]),
                item["requirement_id"],
            )
            for item in payload["distractors"]
        ),
        chart=ChartSize(
            _typed(payload["chart_chunks"]["count"], int),
            _typed(payload["chart_chunks"]["splitter_version"], str),
        ),
    )


def _requirement(item: _Json) -> RequirementLabel:
    cause = item["cause"]
    return RequirementLabel(
        item["requirement_id"],
        tuple(tuple(group) for group in item["alternatives"]),
        None if cause is None else SliceTag(cause),
    )


def _quote(item: _Json) -> Quote:
    return Quote(
        fact=DecidingFact(item["fact"]),
        text=_typed(item["text"], str),
        ranges=tuple(
            (_typed(start, int), _typed(end, int))
            for start, end in ((item["start"], item["end"]), *item["repeats"])
        ),
        places=tuple(
            QuotePlace(
                _typed(place["file"], str),
                _typed(place["page"], int),
                NormalizedBox(*(_typed(value, float) for value in place["box"])),
                None if place["cell"] is None else _cell(*place["cell"]),
            )
            for place in item["places"]
        ),
    )


def _cell(row: object, column: object) -> tuple[int, int]:
    return _typed(row, int), _typed(column, int)


def _query(item: _Json) -> BenchQuery:
    return BenchQuery(
        query_id=item["query_id"],
        requirement_id=item["requirement_id"],
        text=_typed(item["text"], str),
        wording=QueryWording(item["wording"]),
        channel=QueryChannel(item["channel"]),
        answerable=_typed(item["answerable"], bool),
    )
