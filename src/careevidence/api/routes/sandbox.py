"""Reads of the retrieval laboratory. They only show recorded results."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import AwareDatetime, BaseModel

from careevidence.api.document_reads import OpenDocumentReads
from careevidence.api.identity import resolve_actor
from careevidence.api.problems import problem_responses
from careevidence.application.retrieval import ListRecordedRetrievalUseCase
from careevidence.retrieval.recorded import RecordedResult

router = APIRouter(prefix="/v1/sandbox/retrieval", tags=["sandbox"])

type Id = Annotated[str, Query(min_length=1, max_length=200)]


class QueryOption(BaseModel):
    query_id: str
    text: str


class CaseOption(BaseModel):
    case_id: str
    queries: list[QueryOption]


class VariantOption(BaseModel):
    name: str


class RetrievalOptionsDTO(BaseModel):
    """Only what has a recorded result. Both lists are empty when nothing was recorded."""

    cases: list[CaseOption]
    variants: list[VariantOption]


class RetrievalInputsDTO(BaseModel):
    case_id: str
    query_id: str
    query_text: str
    as_of: AwareDatetime
    backend: str
    index_version: str
    splitter_version: str
    filter_version: int
    pool_limit: int


class RetrievalCandidateDTO(BaseModel):
    chunk_id: str
    rank: int
    score: float | None
    source_id: str
    source_title: str | None
    source_version: str
    quote: str


class RetrievalResultDTO(BaseModel):
    """Scores only order the passages of this result. Two results never share a scale."""

    inputs: RetrievalInputsDTO
    variant: str
    config_sha256: str
    legs: list[Literal["lexical", "dense"]]
    reranker_id: str | None
    score_method: Literal["rrf", "reranker"]
    candidates: list[RetrievalCandidateDTO]


def _to_options(results: tuple[RecordedResult, ...]) -> RetrievalOptionsDTO:
    cases: dict[str, dict[str, str]] = {}
    for result in results:
        inputs = result.inputs
        cases.setdefault(inputs.case_id, {})[inputs.query_id] = inputs.query_text
    return RetrievalOptionsDTO(
        cases=[
            CaseOption(
                case_id=case_id,
                queries=[QueryOption(query_id=q, text=t) for q, t in sorted(queries.items())],
            )
            for case_id, queries in sorted(cases.items())
        ],
        variants=[VariantOption(name=name) for name in sorted({r.variant for r in results})],
    )


@router.get("", response_model=RetrievalOptionsDTO, responses=problem_responses(401, 502))
def list_recorded_retrieval(request: Request, response: Response) -> RetrievalOptionsDTO:
    """List the cases, queries and variants with a recorded result."""
    actor = resolve_actor(request)
    use_case: ListRecordedRetrievalUseCase = request.app.state.list_recorded_retrieval_use_case
    response.headers["Cache-Control"] = "private, no-store"
    return _to_options(use_case.execute(actor))


@router.get(
    "/result", response_model=RetrievalResultDTO, responses=problem_responses(401, 404, 502)
)
def read_recorded_retrieval(
    request: Request, response: Response, case_id: Id, query_id: Id, variant: Id
) -> RetrievalResultDTO:
    """Return one recorded ranking."""
    actor = resolve_actor(request)
    open_reads: OpenDocumentReads = request.app.state.open_document_reads
    found = open_reads().retrieval.execute(actor, case_id, query_id, variant)
    response.headers["Cache-Control"] = "private, no-store"
    content = found.model_dump(exclude={"schema_version", "tenant_id", "patient_id"})
    return RetrievalResultDTO.model_validate(content)
