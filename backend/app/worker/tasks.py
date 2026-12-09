import logging

from celery.utils.log import get_task_logger
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import models
from app.config import Config
from app.lib.file_parser import FileParser
from app.lib.similarity import DocumentSmilarity
from app.repository import EmbeddingsRepository
from app.services.database import SessionLocal
from app.services.vector_database import get_collection
from app.worker.setup import celery_app

logger: logging.Logger = get_task_logger(__name__)


@celery_app.task(name="documents.process_document")
def process_document(document_id: str) -> str:
    """Parse an uploaded .docx into chunks, store the chunks, write the
    rendered HTML to Config.HTML_DIR and mark the document processed, then
    send it on to compute_document_similarity.

    Commits once: on success with the new chunks, on failure with the
    "failed" status. Either way the document's previous similarity results
    are cleared, since they belong to the old chunks."""
    with SessionLocal() as db:
        document = db.get(models.Document, document_id)
        if document is None:
            logger.warning("Document %s no longer exists; skipping", document_id)
            return "missing"

        try:
            file_path = Config.STORAGE_DIR / document.file_name
            parser = FileParser.parse(document.id, file_path)

            # Save the HTML. Each chunk <div> carries data-chunk-id, which is
            # also the chunk's row id, so the report can highlight matches.
            Config.HTML_DIR.mkdir(parents=True, exist_ok=True)
            (Config.HTML_DIR / f"{document.id}.html").write_text(
                parser.document_html, encoding="utf-8"
            )

            # Clear the previous results, which point at the old chunks
            db.execute(
                delete(models.SimilarChunk).where(
                    models.SimilarChunk.document_id == document.id
                )
            )
            document.similarity_score = None

            # Replace the old chunks with the parser's
            db.execute(
                delete(models.DocumentChunk).where(
                    models.DocumentChunk.document_id == document.id
                )
            )
            db.add_all(
                models.DocumentChunk(
                    id=chunk["chunk_id"],
                    document_id=document.id,
                    index=index,
                    content=chunk["text"],
                )
                for index, chunk in enumerate(parser.chunks)
            )

            document.status = "processed"
            db.commit()
        except Exception:
            db.rollback()
            # The old chunks are kept, but their results are cleared all the
            # same, so a failed reprocess never shows a stale score
            db.execute(
                delete(models.SimilarChunk).where(
                    models.SimilarChunk.document_id == document.id
                )
            )
            document.similarity_score = None
            document.status = "failed"
            db.commit()
            logger.exception("Failed to process document %s", document_id)
            raise

    logger.info("Processed document %s (%d chunks)", document_id, len(parser.chunks))
    compute_document_similarity.delay(document_id)
    return "processed"


def get_threshold(db: Session, document_id: str) -> int:
    """The chunk similarity threshold for a document: the one set on its
    latest submission, or Config.CHUNK_SIMILARITY_THRESHOLD if it was never
    submitted (such as an admin's bulk upload)."""
    threshold = (
        db.execute(
            select(models.Submission.similarity_threshold)
            .where(models.Submission.document_id == document_id)
            .order_by(models.Submission.submitted_at.desc())
        )
        .scalars()
        .first()
    )
    return Config.CHUNK_SIMILARITY_THRESHOLD if threshold is None else threshold


@celery_app.task(name="documents.compute_document_similarity")
def compute_document_similarity(document_id: str) -> str:
    """Score the document against the original (unflagged) chunks of the
    documents uploaded before it, store its chunk embeddings in the vector
    database, and save the score and matched chunks with the "complete"
    status in one commit.

    Each of the document's chunks is stored flagged when it matched an
    earlier chunk, and unflagged otherwise, so the vector database agrees
    with the SimilarChunk rows: later documents are matched to the
    originals, not to copies.

    Every document is scored the same way, submitted or not. A submission
    only supplies its similarity threshold; a document without one uses
    Config.CHUNK_SIMILARITY_THRESHOLD.

    Runs after process_document. A failure here leaves the document
    "processed" with no score (similarity_score None), since its chunks and
    HTML are fine; the error is logged and the task can be run again."""
    with SessionLocal() as db:
        document = db.get(models.Document, document_id)
        if document is None:
            logger.warning("Document %s no longer exists; skipping", document_id)
            return "missing"

        chunks = list(
            db.execute(
                select(models.DocumentChunk)
                .where(models.DocumentChunk.document_id == document.id)
                .order_by(models.DocumentChunk.index)
            ).scalars()
        )
        embeddings_repo = EmbeddingsRepository(get_collection())

        try:
            # The search only covers earlier documents, so it does not need
            # this document's own embeddings
            similarity = DocumentSmilarity.calculate_similarity(
                document, chunks, embeddings_repo, get_threshold(db, document.id)
            )

            # Matches can point at documents removed from the database but
            # not yet from the vector database; drop those rather than save a
            # dangling reference
            existing_ids = set(
                db.execute(
                    select(models.DocumentChunk.id).where(
                        models.DocumentChunk.id.in_(
                            {s.matched_chunk_id for s in similarity.similar_chunks}
                        )
                    )
                ).scalars()
            )

            # Replace the previous matches and set the score together
            db.execute(
                delete(models.SimilarChunk).where(
                    models.SimilarChunk.document_id == document.id
                )
            )
            db.add_all(
                models.SimilarChunk(
                    document_id=document.id,
                    document_chunk_id=similar.chunk_id,
                    matched_chunk_id=similar.matched_chunk_id,
                    similarity_score=similar.similarity_score,
                )
                for similar in similarity.similar_chunks
                if similar.matched_chunk_id in existing_ids
            )

            # Flag exactly the chunks saved as matches above. Reprocessing
            # gives the chunks new ids, so the old embeddings go first.
            flagged_ids = {
                similar.chunk_id
                for similar in similarity.similar_chunks
                if similar.matched_chunk_id in existing_ids
            }
            embeddings_repo.delete_document_chunks(document.id)
            embeddings_repo.add_chunks(
                [
                    models.ChunkEmbedding.from_chunk(
                        chunk, document, flagged=chunk.id in flagged_ids
                    )
                    for chunk in chunks
                ]
            )
            document.similarity_score = similarity.similarity_score
            document.status = "complete"
            db.commit()
        except Exception:
            db.rollback()
            logger.exception(
                "Failed to compute similarity for document %s", document_id
            )
            raise

    logger.info(
        "Scored document %s: %d%% (%d similar chunks)",
        document_id,
        similarity.similarity_score,
        len(similarity.similar_chunks),
    )
    return "scored"
