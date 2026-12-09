from collections.abc import Iterable
from typing import Any


def percent(part: int, whole: int) -> int:
    """part/whole as a whole-number percentage, rounded half up (2/3 -> 67)."""
    if whole == 0:
        return 0
    return (200 * part + whole) // (2 * whole)


def similarity_band(score: int | None) -> str:
    """The band a 0-100 similarity score falls in: low, medium or high.
    Empty while the document has no score yet."""
    if score is None:
        return ""
    if score < 25:
        return "low"
    if score < 50:
        return "medium"
    return "high"


class SimilarityReport:
    """Builds a document's similarity report from parts the caller fetched:
    no database access here. The result fits
    schemas.DocumentSimilarityReportResponse.

    - document: the document row with its author's name, as
      DocumentRepository.get_document_with_author returns it
    - total_chunks: how many chunks the document has
    - matches: one row per matched chunk pair, as
      DocumentRepository.get_similarity_matches returns them
    - similarity_threshold: the submission's threshold
    """

    def __init__(
        self,
        document: Any,
        total_chunks: int,
        matches: Iterable[Any],
        similarity_threshold: int,
    ):
        self.document = document
        self.total_chunks = total_chunks
        self.matches = matches
        self.similarity_threshold = similarity_threshold

    def build(self) -> dict:
        return {
            **self.document._mapping,
            "similarity_score": self.document.similarity_score,
            "similarity_threshold": self.similarity_threshold,
            "similarity_band": similarity_band(self.document.similarity_score),
            "similar_documents": self._similar_documents(),
        }

    def _similar_documents(self) -> list[dict]:
        """Every other document the matches point at, with its matched
        passage pairs and a score, highest score first."""
        sources: dict[str, dict] = {}
        matched_own_chunks: dict[str, set[str]] = {}
        for match in self.matches:
            source = sources.setdefault(
                match.source_id,
                {
                    "id": match.source_id,
                    "original_file_name": match.original_file_name,
                    "uploaded_year": match.uploaded_at.year,
                    "author_name": match.author_name,
                    "similar_chunks": [],
                },
            )
            source["similar_chunks"].append(
                {
                    "chunk": {
                        "id": match.own_chunk_id,
                        "content": match.own_chunk_content,
                    },
                    "matched_chunk": {
                        "id": match.matched_chunk_id,
                        "content": match.matched_chunk_content,
                    },
                    "similarity_score": match.similarity_score,
                }
            )
            matched_own_chunks.setdefault(match.source_id, set()).add(
                match.own_chunk_id
            )
        # A source's score: share of this document's passages that matched it
        for source_id, source in sources.items():
            source["similarity_score"] = percent(
                len(matched_own_chunks[source_id]), self.total_chunks
            )
        return sorted(
            sources.values(), key=lambda s: s["similarity_score"], reverse=True
        )
