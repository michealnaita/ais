from __future__ import annotations

from dataclasses import dataclass
from itertools import batched

from app.models import Document, DocumentChunk
from app.repository import EmbeddingsRepository


@dataclass
class SimilarChunk:
    chunk_id: str
    matched_chunk_id: str
    matched_document_id: str
    similarity_score: int  # 0-100


class DocumentSmilarity:
    # Chunks sent to the vector database per query. Each query embeds its
    # chunks in one go, so this bounds the memory a large document needs.
    BATCH_SIZE = 100

    similar_chunks: list[SimilarChunk]

    def __init__(
        self,
        document: Document,
        chunks: list[DocumentChunk],
        embeddings_repo: EmbeddingsRepository,
        threshold: int,
    ):
        """threshold: the similarity (0-100) at or above which a chunk counts
        as matching an earlier chunk."""
        self.document = document
        self.threshold = threshold
        self.embeddings_repo = embeddings_repo
        self.chunks = chunks
        self.similar_chunks = []
        self.similarity_score = 0

    def find_similar_chunks(self) -> list[SimilarChunk]:
        """Search the vector database for each chunk of the document, keeping
        only matches from documents uploaded before this one."""
        self.similar_chunks = []
        for batch in batched(self.chunks, self.BATCH_SIZE):
            batch_matches = self.embeddings_repo.find_similar_chunks(
                batch, uploaded_before=self.document.uploaded_at
            )
            # One list of matches per chunk, in the order the chunks were sent
            for chunk, matches in zip(batch, batch_matches, strict=True):
                for match, score in matches:
                    # A chunk at or above the threshold is a match. Both
                    # are whole numbers 0-100
                    if score >= self.threshold:
                        self.similar_chunks.append(
                            SimilarChunk(
                                chunk_id=chunk.id,
                                matched_chunk_id=match.id,
                                matched_document_id=match.document_id,
                                similarity_score=score,
                            )
                        )
        return self.similar_chunks

    @staticmethod
    def calculate_similarity(
        document: Document,
        chunks: list[DocumentChunk],
        embeddings_repo: EmbeddingsRepository,
        threshold: int,
    ) -> DocumentSmilarity:
        similarity = DocumentSmilarity(document, chunks, embeddings_repo, threshold)
        similarity.find_similar_chunks()
        similarity.similarity_score = similarity.document_score()
        # Rounding down can leave a score of 0 with a few matches (1 chunk in
        # 300). A document that scores 0 shows no matches, so its report
        # agrees with its score.
        if similarity.similarity_score == 0:
            similarity.similar_chunks = []
        return similarity

    def document_score(self) -> int:
        """Share of the document's chunks (0-100) with at least one similar
        chunk, rounded down: a document only reaches a score once it has
        fully met it, so 29.9% stays 29 and is not flagged at 30. A chunk
        with several matches counts once."""
        matched_chunks = {similar.chunk_id for similar in self.similar_chunks}
        if not self.chunks:
            return 0
        # Floor division in whole numbers, so no float can round it wrong
        return 100 * len(matched_chunks) // len(self.chunks)
