from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app import schemas
from app.config import Config
from app.lib.similarity_report import SimilarityReport
from app.repository import (
    AssignmentRepository,
    DocumentInUseError,
    DocumentRepository,
    EmbeddingsRepository,
    SubmissionRepository,
    SystemLogRepository,
)
from app.services.auth import get_current_user
from app.worker.utils import queue_documents, rescore_documents

router = APIRouter()

NOT_PROCESSED = "Document has not been processed yet"
PROCESSING_FAILED = "Document processing failed"


def get_similarity_report(document_repo: DocumentRepository, submission):
    """The similarity report of the submission's document, built from what
    the repository returns.

    - complete: the full report, with the score and similar documents
    - processed: parsed but not scored yet, so the similar chunks are not
      fetched: no score and an empty list of similar documents
    - any other status (queued, failed): None"""
    document = document_repo.get_document_with_author(submission.document_id)
    if document is None or document.status not in ("processed", "complete"):
        return None
    if document.status == "processed":
        total_chunks, matches = 0, []
    else:
        total_chunks = document_repo.count_chunks(submission.document_id)
        matches = document_repo.get_similarity_matches(submission.document_id)
    return SimilarityReport(
        document=document,
        total_chunks=total_chunks,
        matches=matches,
        similarity_threshold=submission.similarity_threshold,
    ).build()


def remove_document(
    document_repo: DocumentRepository,
    embeddings_repo: EmbeddingsRepository,
    document,
) -> bool:
    """Delete the document everywhere: database rows, chunk embeddings,
    stored file and rendered HTML. A document whose chunks are the source of
    another document's matches is kept whole instead, so the database and
    the vector database stay in step. Returns whether it was deleted."""
    try:
        document_repo.delete_document(document.id)
    except DocumentInUseError:
        return False
    embeddings_repo.delete_document_chunks(document.id)
    (Config.STORAGE_DIR / document.file_name).unlink(missing_ok=True)
    (Config.HTML_DIR / f"{document.id}.html").unlink(missing_ok=True)
    return True


def get_viewable_submission(
    submission_id: str,
    submissions_repo: SubmissionRepository,
    current_user: schemas.AuthJWTPayload,
):
    """The submission record, if the current user may view it: the student
    who submitted, the assignment's instructor, or an admin."""
    submission = submissions_repo.get_submission_record(submission_id)
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found")
    allowed = (
        current_user.role == schemas.UserRole.ADMIN
        or submission.user_id == current_user.id
        or submission.assignment.instructor_id == current_user.id
    )
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return submission


def ensure_processing_not_failed(document):
    if document.status == "failed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=PROCESSING_FAILED)


@router.get("/", response_model=list[schemas.SubmissionResponse])
def get_submissions(
    submissions_repo: Annotated[SubmissionRepository, Depends(SubmissionRepository)],
    assignments_repo: Annotated[AssignmentRepository, Depends(AssignmentRepository)],
    current_user: Annotated[schemas.AuthJWTPayload, Depends(get_current_user)],
    user_id: Annotated[str | None, Query(alias="userId")] = None,
    assignment_id: Annotated[str | None, Query(alias="assignmentId")] = None,
):
    is_admin = current_user.role == schemas.UserRole.ADMIN

    if assignment_id is not None:
        assignment = assignments_repo.get_assignment(assignment_id)
        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment not found")
        if not is_admin and assignment.instructor_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden"
            )
        return submissions_repo.get_assignment_submissions(assignment_id)

    user_id = user_id or current_user.id
    if not is_admin and user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return submissions_repo.get_user_submissions(user_id)


@router.get("/{submission_id}", response_model=schemas.SubmissionDetailResponse)
def get_submission(
    submission_id: str,
    submissions_repo: Annotated[SubmissionRepository, Depends(SubmissionRepository)],
    document_repo: Annotated[DocumentRepository, Depends(DocumentRepository)],
    current_user: Annotated[schemas.AuthJWTPayload, Depends(get_current_user)],
):
    """A submission together with its document's similarity report."""
    submission = get_viewable_submission(submission_id, submissions_repo, current_user)

    return {
        **submissions_repo.get_submission(submission_id)._mapping,
        "similarity_report": get_similarity_report(document_repo, submission),
    }


@router.get(
    "/{submission_id}/similarity-report",
    response_model=schemas.DocumentSimilarityReportResponse,
)
def get_submission_similarity_report(
    submission_id: str,
    submissions_repo: Annotated[SubmissionRepository, Depends(SubmissionRepository)],
    document_repo: Annotated[DocumentRepository, Depends(DocumentRepository)],
    current_user: Annotated[schemas.AuthJWTPayload, Depends(get_current_user)],
):
    """The similarity report of the submitted document. 409 while it is
    queued or if processing failed. A "processed" document (not scored yet)
    gets a report with no score and no similar documents."""
    submission = get_viewable_submission(submission_id, submissions_repo, current_user)
    ensure_processing_not_failed(submission.document)
    report = get_similarity_report(document_repo, submission)
    if report is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NOT_PROCESSED)
    return report


@router.get(
    "/{submission_id}/html-preview",
    response_model=schemas.DocumentHtmlPreviewResponse,
)
def get_submission_html_preview(
    submission_id: str,
    submissions_repo: Annotated[SubmissionRepository, Depends(SubmissionRepository)],
    current_user: Annotated[schemas.AuthJWTPayload, Depends(get_current_user)],
):
    """The submitted document rendered as HTML by the worker. The status
    reflects HTML parsing only, not the similarity check.

    - queued: 200, status "processing", no HTML
    - failed, no HTML file: parsing failed. 200, status "failed", no HTML
    - failed, HTML file present: parsing worked (only similarity failed).
      200, status "processed", with the HTML
    - processed or complete: 200 with the HTML (status "processed"), or 404
      if the file is missing
    """
    submission = get_viewable_submission(submission_id, submissions_repo, current_user)
    document = submission.document
    # Check the file first: what a "failed" status means depends on it
    html_path = Config.HTML_DIR / f"{document.id}.html"
    html = html_path.read_text(encoding="utf-8") if html_path.is_file() else None

    if document.status == "failed":
        if html is None:
            return schemas.DocumentHtmlPreviewResponse(
                html_content=None, status="failed"
            )
        return schemas.DocumentHtmlPreviewResponse(html_content=html, status="processed")
    if document.status not in ("processed", "complete"):
        # A re-queued document keeps its old file; don't serve stale HTML
        return schemas.DocumentHtmlPreviewResponse(
            html_content=None, status="processing"
        )
    if html is None:
        raise HTTPException(status_code=404, detail="HTML preview not found")
    return schemas.DocumentHtmlPreviewResponse(html_content=html, status="processed")


@router.post("/", response_model=schemas.SubmissionResponse)
def create_submission(
    data: schemas.CreateSubmissionInput,
    submissions_repo: Annotated[SubmissionRepository, Depends(SubmissionRepository)],
    assignments_repo: Annotated[AssignmentRepository, Depends(AssignmentRepository)],
    document_repo: Annotated[DocumentRepository, Depends(DocumentRepository)],
    embeddings_repo: Annotated[EmbeddingsRepository, Depends(EmbeddingsRepository)],
    logs: Annotated[SystemLogRepository, Depends(SystemLogRepository)],
    current_user: Annotated[schemas.AuthJWTPayload, Depends(get_current_user)],
):
    assignment = assignments_repo.get_assignment(data.assignment_id)
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    if not assignments_repo.is_enrolled(current_user.id, data.assignment_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not enrolled in assignment"
        )

    document = document_repo.get_document(data.document_id)
    # If document is missing or belongs to other user then raise 404 error
    if not document or document.author_id != current_user.id:
        raise HTTPException(status_code=404, detail="Document not found")

    if assignment.status != schemas.AssignmentStatus.OPEN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Assignment is closed"
        )

    # A resubmission replaces the student's existing submission and removes
    # the old document, unless it is the source of another document's matches
    submission = submissions_repo.get_user_assignment_submission(
        current_user.id, data.assignment_id
    )
    if submission and submission.document_id == data.document_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document is already submitted to this assignment",
        )
    if submission:
        prev_submitted_document = document_repo.get_document(submission.document_id)
        submission = submissions_repo.replace_submission_document(
            submission, data.document_id
        )
        remove_document(document_repo, embeddings_repo, prev_submitted_document)
        log_type, verb = schemas.LogType.SUBMISSION_REPLACED, "resubmitted"
    else:
        submission = submissions_repo.create_submission(data, current_user.id)
        log_type, verb = schemas.LogType.SUBMISSION_CREATED, "submitted"
    # A submitted document is kept for good, so it no longer expires
    document_repo.persist_documents([document.id])
    # Only documents that haven't been processed yet go to the worker
    queue_documents(document_repo.get_queued_document_ids([document.id]))
    logs.log(
        log_type,
        "api.submissions",
        f'{current_user.email} {verb} "{document.original_file_name}" '
        f'to "{assignment.title}"',
    )
    return submissions_repo.get_submission(submission.id)


@router.patch(
    "/{submission_id}/similarity-threshold",
    response_model=schemas.SubmissionResponse,
)
def update_similarity_threshold(
    submission_id: str,
    data: schemas.UpdateSimilarityThresholdInput,
    submissions_repo: Annotated[SubmissionRepository, Depends(SubmissionRepository)],
    logs: Annotated[SystemLogRepository, Depends(SystemLogRepository)],
    current_user: Annotated[schemas.AuthJWTPayload, Depends(get_current_user)],
):
    if current_user.role != schemas.UserRole.INSTRUCTOR:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    submission = submissions_repo.get_submission_record(submission_id)
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found")
    if submission.assignment.instructor_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    # Same value: nothing would change, so don't throw away the current results
    previous = submission.similarity_threshold
    if data.similarity_threshold != previous:
        submissions_repo.set_similarity_threshold(submission, data.similarity_threshold)
        # Only the scoring is redone: the chunks keep their ids, which other
        # documents' matches may point at
        rescore_documents([submission.document_id])
        logs.log(
            schemas.LogType.SUBMISSION_THRESHOLD_CHANGED,
            "api.submissions",
            f"{current_user.email} changed the similarity threshold of "
            f'"{submission.document.original_file_name}" in '
            f'"{submission.assignment.title}" from {previous} to '
            f"{data.similarity_threshold}; document sent for rescoring",
        )
    return submissions_repo.get_submission(submission_id)
