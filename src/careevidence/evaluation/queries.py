"""Wording and channel of the queries of a case, and the choice of which ones a check counts.

The values are the ones of section 4 of ``docs/evaluation/case-specification.md``.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import SerializerFunctionWrapHandler, model_serializer, model_validator

from careevidence.evaluation.contracts import Record


class QueryWording(StrEnum):
    DESCRIPTION = "description"
    IDENTIFIER = "identifier"
    PARAPHRASE = "paraphrase"


class QueryChannel(StrEnum):
    TEXT = "text"
    STRUCTURED = "structured"


class QueryKind(Record):
    wording: QueryWording
    channel: QueryChannel


class QueryFilter(Record):
    """The queries that count. A name that is absent accepts every value."""

    wording: QueryWording | None = None
    channel: QueryChannel | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.wording is None and self.channel is None:
            raise ValueError("a filter names a wording or a channel")
        return self

    def accepts(self, kind: QueryKind | None) -> bool:
        """A query of unknown kind is never accepted."""
        return (
            kind is not None
            and self.wording in (None, kind.wording)
            and self.channel in (None, kind.channel)
        )


class CountsQueries(Record):
    """A record that can say which queries it counts. Without a filter, it counts all."""

    queries: QueryFilter | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        """Leave an absent filter out, so a record without it keeps its text and its hash."""
        fields: dict[str, object] = handler(self)
        if self.queries is None:
            del fields["queries"]
        return fields
