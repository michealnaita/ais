"""Helpers the API uses to talk to the Celery worker: sending documents to
it and checking whether it is running."""

import logging
from typing import Literal

from app.worker import tasks
from app.worker.setup import celery_app

logger = logging.getLogger(__name__)

# How long the dashboard waits on Redis and on worker replies, in seconds
TIMEOUT = 1.0

WorkerStatus = Literal["running", "stopped"]


def queue_documents(document_ids: list[str]) -> list[str]:
    """Send each document to the processing worker. Only three places may do
    this: a student submitting a document to an assignment, an admin
    persisting documents through POST /documents/bulk-upload, and an
    instructor changing a submission's similarity threshold.

    A broker error is logged rather than raised: the caller's database change
    is already committed, and the document stays "queued", so an admin can
    send it again through the bulk endpoint. Returns the ids that were sent."""
    sent = []
    for document_id in document_ids:
        try:
            tasks.process_document.delay(document_id)
        except Exception:
            logger.exception("Could not queue document %s for processing", document_id)
        else:
            sent.append(document_id)
    return sent


def rescore_documents(document_ids: list[str]) -> list[str]:
    """Send each document straight to the similarity task, keeping its
    chunks: for a new threshold, which changes the matches but not the
    parsing. The chunks keep their ids, so other documents' matches that
    point at them stay valid. Errors are handled as in queue_documents.
    Returns the ids that were sent."""
    sent = []
    for document_id in document_ids:
        try:
            tasks.compute_document_similarity.delay(document_id)
        except Exception:
            logger.exception("Could not queue document %s for scoring", document_id)
        else:
            sent.append(document_id)
    return sent


def get_worker_status() -> WorkerStatus:
    """"running" when at least one Celery worker answers a ping, otherwise
    "stopped" (no workers, or Redis is unreachable so no jobs can run)."""
    try:
        # Fail fast if Redis is down instead of retrying for a long time
        with celery_app.connection_for_write() as connection:
            connection.ensure_connection(max_retries=1, timeout=TIMEOUT)
        replies = celery_app.control.inspect(timeout=TIMEOUT).ping()
    except Exception as error:
        logger.warning("Celery broker unreachable: %s", error)
        return "stopped"
    return "running" if replies else "stopped"
