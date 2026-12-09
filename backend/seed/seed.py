"""Seed the database with the class in seed/class.json, for development:
the instructor and students (all with SEED_PASSWORD), the assignment, the
enrollments, each student's uploaded document and submission, and then the
worker pipeline (parsing, embeddings, similarity) run on every submission.
A student with no "submission" in the class file gets an account only: not
enrolled in any assignment and with no documents.

To start over, run seed/reset.py first.

Run from backend/:

    uv run python -m seed.seed

The Celery tasks run inline in this process, so no worker or Redis is needed.
Running it again only adds what is missing.
"""

import json
import logging
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas, utils
from app.config import Config
from app.repository import (
    AssignmentRepository,
    DocumentRepository,
    SubmissionRepository,
    SystemLogRepository,
    UserRepository,
)
from app.routes.documents import DOCX_EXTENSION, DOCX_MIME_TYPE
from app.services.database import SessionLocal
from app.services.setup import setup
from app.worker.setup import celery_app
from app.worker.utils import queue_documents

# Run the worker's tasks in this process, one after another, so processing
# and similarity happen in upload order without a broker or worker
celery_app.conf.task_always_eager = True
celery_app.conf.task_eager_propagates = True

logger = logging.getLogger(__name__)

SEED_DIR = Path(__file__).resolve().parent
CLASS_FILE = SEED_DIR / "class.json"
LOG_SOURCE = "seed"

# Every seeded account logs in with this password
SEED_PASSWORD = "1234"

# Academic titles left out of the instructor's first name
TITLES = {"assoc.", "asst.", "prof.", "dr."}


def split_name(full_name: str) -> tuple[str, str]:
    """(first name, last name), leaving out titles such as "Prof. Dr."."""
    parts = [p for p in full_name.split() if p.lower() not in TITLES]
    return " ".join(parts[:-1]), parts[-1]


def to_local_naive(value: str) -> datetime:
    """An ISO time as naive local time, like the models' datetime.now
    defaults."""
    return datetime.fromisoformat(value).astimezone().replace(tzinfo=None)


def to_utc_naive(value: str) -> datetime:
    """An ISO time as naive UTC, how assignment deadlines are stored."""
    return (
        datetime.fromisoformat(value).astimezone(timezone.utc).replace(tzinfo=None)
    )


def seed_users(db: Session, data: dict) -> dict[str, models.User]:
    """Create the instructor and students that don't exist yet, matched by
    email. Returns every account in the class file, keyed by email."""
    people = [(data["instructor"], schemas.UserRole.INSTRUCTOR)] + [
        (student, schemas.UserRole.STUDENT) for student in data["students"]
    ]
    users = []
    for person, role in people:
        first, last = split_name(person["name"])
        users.append(
            schemas.CreateUserInput(
                email=person["email"],
                first_name=first,
                last_name=last,
                role=role,
                password=SEED_PASSWORD,
            )
        )

    user_repo = UserRepository(db)
    emails = [user.email for user in users]
    existing = {user.email for user in user_repo.get_users_by_email(emails)}
    new_users = [user for user in users if user.email not in existing]
    if new_users:
        # Hashed once and shared: every account has the same password
        password_hash = utils.Password(SEED_PASSWORD).get_hash()
        user_repo.create_users([(user, password_hash) for user in new_users])
        SystemLogRepository(db).log(
            schemas.LogType.USERS_CREATED,
            LOG_SOURCE,
            f"Seeded {len(new_users)} account(s)",
        )
    logger.info("Users: %d created, %d existing", len(new_users), len(existing))
    return {user.email: user for user in user_repo.get_users_by_email(emails)}


def seed_assignment(
    db: Session, data: dict, instructor: models.User
) -> models.Assignment:
    """The class file's assignment, created for the instructor if missing."""
    title = data["assignment"]["title"]
    assignment = (
        db.execute(
            select(models.Assignment).where(
                models.Assignment.instructor_id == instructor.id,
                models.Assignment.title == title,
            )
        )
        .scalars()
        .first()
    )
    if assignment:
        logger.info('Assignment "%s" already exists', title)
        return assignment

    course = data["course"]
    # model_construct skips validation: the deadline is in the past, which
    # the API would refuse
    assignment_input = schemas.CreateAssignmentInput.model_construct(
        title=title,
        description=f"{course['code']} {course['title']} ({course['semester']})",
        enrollment_code=course["code"].replace(" ", "")[:10],
        deadline=to_utc_naive(data["assignment"]["due_at"]),
    )
    assignment = AssignmentRepository(db).create_assignment(
        assignment_input, instructor.id
    )
    SystemLogRepository(db).log(
        schemas.LogType.ASSIGNMENT_CREATED,
        LOG_SOURCE,
        f'{instructor.email} created "{title}"',
    )
    logger.info('Created assignment "%s"', title)
    return assignment


def seed_enrollments(
    db: Session, assignment: models.Assignment, students: list[models.User]
) -> None:
    assignment_repo = AssignmentRepository(db)
    enrolled = assignment_repo.get_enrolled_user_ids(assignment.id)
    missing = [student for student in students if student.id not in enrolled]
    if missing:
        assignment_repo.enroll_users([s.id for s in missing], assignment.id)
        SystemLogRepository(db).log(
            schemas.LogType.STUDENTS_ENROLLED,
            LOG_SOURCE,
            f'Enrolled {len(missing)} student(s) in "{assignment.title}"',
        )
    logger.info("Enrollments: %d created", len(missing))


def seed_submission(
    db: Session,
    assignment: models.Assignment,
    student: models.User,
    submission_data: dict,
) -> models.Document | None:
    """Upload the student's document and submit it, dated as in the class
    file. Returns the new document, or None if the student had already
    submitted."""
    submissions_repo = SubmissionRepository(db)
    document_repo = DocumentRepository(db)
    logs = SystemLogRepository(db)

    if submissions_repo.get_user_assignment_submission(student.id, assignment.id):
        logger.info("%s has already submitted", student.email)
        return None

    source = SEED_DIR / submission_data["file"]
    if not source.is_file():
        raise FileNotFoundError(f"Submission file not found: {source}")

    # Stored like an upload: under a generated name, the source left in place
    file_name = f"{uuid.uuid4()}{DOCX_EXTENSION}"
    Config.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    file_path = Config.STORAGE_DIR / file_name
    shutil.copyfile(source, file_path)
    try:
        document = document_repo.create_document(
            schemas.CreateDocumentInput(
                file_name=file_name,
                original_file_name=source.name,
                size=file_path.stat().st_size,
                mime_type=DOCX_MIME_TYPE,
                author_id=student.id,
            )
        )
    except Exception:
        file_path.unlink(missing_ok=True)
        raise
    logs.log(
        schemas.LogType.DOCUMENT_UPLOADED,
        LOG_SOURCE,
        f'{student.email} uploaded "{source.name}" ({document.size} bytes)',
    )

    submission = submissions_repo.create_submission(
        schemas.CreateSubmissionInput(
            assignment_id=assignment.id, document_id=document.id
        ),
        student.id,
    )

    # Backdate both: similarity only compares a document with the ones
    # uploaded before it, so the class file's order decides who matches whom
    submitted_at = to_local_naive(submission_data["submitted_at"])
    submission.submitted_at = submitted_at
    document_record = document_repo.get_document(document.id)
    document_record.uploaded_at = submitted_at
    db.commit()

    # A submitted document is kept for good
    document_repo.persist_documents([document.id])
    logs.log(
        schemas.LogType.SUBMISSION_CREATED,
        LOG_SOURCE,
        f'{student.email} submitted "{source.name}" to "{assignment.title}"',
    )
    logger.info("Submitted %s for %s", source.name, student.email)
    return document_record


def seed(db: Session) -> None:
    """Seed the class file. Refuses to run in production, since every
    account shares a known password."""
    if Config.ENVIRONMENT == "production":
        raise RuntimeError("Refusing to seed accounts in production")

    data = json.loads(CLASS_FILE.read_text(encoding="utf-8"))

    users = seed_users(db, data)
    instructor = users[data["instructor"]["email"]]
    assignment = seed_assignment(db, data, instructor)

    # Students with a submission, in submission order. A student without one
    # only gets an account: no enrollment, document or submission.
    students_data = sorted(
        (s for s in data["students"] if s.get("submission")),
        key=lambda s: datetime.fromisoformat(s["submission"]["submitted_at"]),
    )
    students = [users[s["email"]] for s in students_data]
    seed_enrollments(db, assignment, students)

    for student, student_data in zip(students, students_data, strict=True):
        seed_submission(db, assignment, student, student_data["submission"])

    # Process every submitted document still queued, oldest upload first, so
    # each one is indexed before the later ones are compared with it
    queued = list(
        db.execute(
            select(models.Document.id)
            .join(models.Submission, models.Submission.document_id == models.Document.id)
            .where(
                models.Submission.assignment_id == assignment.id,
                models.Document.status == "queued",
            )
            .order_by(models.Document.uploaded_at)
        ).scalars()
    )
    logger.info("Processing %d document(s)", len(queued))
    queue_documents(queued)

    # The tasks wrote through their own sessions
    db.expire_all()
    print(f"\n{'Student':<40} {'Status':<10} Similarity")
    for row in SubmissionRepository(db).get_assignment_submissions(assignment.id):
        score = "-" if row.document_similarity is None else f"{row.document_similarity}%"
        print(f"{row.submitted_by:<40} {row.document_status:<10} {score}")
    print(f"\nAll accounts use the password {SEED_PASSWORD!r}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Creates any missing tables and the default admin
    setup()
    with SessionLocal() as db:
        seed(db)
