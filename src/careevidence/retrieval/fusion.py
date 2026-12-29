"""Reciprocal rank fusion, done here so that every backend is fused the same way."""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction

from careevidence.domain.validation import require
from careevidence.retrieval.contracts import Candidate, IndexedChunk, LegResult, Placement

DEFAULT_RANK_CONSTANT = 60


def fuse(
    results: Sequence[LegResult], *, limit: int, rank_constant: int = DEFAULT_RANK_CONSTANT
) -> tuple[Candidate, ...]:
    """Merge legs of one search into a single ranking without repeated chunks.

    Each leg adds ``1 / (rank_constant + rank)``. Sums are exact fractions, so equal scores are
    really equal; ties go to the best single rank and then to the chunk ID.
    """
    require(limit >= 1, "Fusion limit must be positive.")
    require(rank_constant >= 1, "Rank constant must be positive.")
    if not results:
        return ()
    first = results[0]
    require(len({r.leg for r in results}) == len(results), "Each leg can be fused only once.")
    require(
        all(
            (r.scope, r.query, r.backend, r.index_version)
            == (first.scope, first.query, first.backend, first.index_version)
            for r in results
        ),
        "Only legs of the same search and index can be fused.",
    )
    items: dict[str, IndexedChunk] = {}
    placements: dict[str, list[Placement]] = {}
    for result in results:
        for rank, hit in enumerate(result.hits, start=1):
            chunk_id = hit.item.chunk.chunk_id
            known = items.setdefault(chunk_id, hit.item)
            require(known == hit.item, "Legs disagree about the same chunk.")
            placements.setdefault(chunk_id, []).append(Placement(result.leg, rank, hit.score))
    totals = {
        chunk_id: sum((Fraction(1, rank_constant + p.rank) for p in placed), Fraction())
        for chunk_id, placed in placements.items()
    }
    ordered = sorted(totals, key=lambda c: (-totals[c], min(p.rank for p in placements[c]), c))
    return tuple(
        Candidate(
            item=items[chunk_id],
            rank=rank,
            fused_score=float(totals[chunk_id]),
            placements=tuple(sorted(placements[chunk_id], key=lambda p: p.leg)),
            visibility=first.scope.visibility(items[chunk_id].source),
        )
        for rank, chunk_id in enumerate(ordered[:limit], start=1)
    )
