"""Reset the server to a clean state, for development: drops every database
table, deletes the chunk embeddings collection, removes every stored
document and rendered HTML file, and clears the Redis database used by
Celery (queued tasks and results). Then recreates the empty tables and the
default admin, as on a fresh start.

Run from backend/, ideally with the API and worker stopped:

    uv run python -m seed.reset          # asks before deleting
    uv run python -m seed.reset --yes    # no prompt

Then seed again with:

    uv run python -m seed.seed
"""

import argparse
import logging
import shutil
from pathlib import Path

import redis

from app import models  # noqa: F401  (registers every table on Base)
from app.config import Config
from app.services.database import Base, engine
from app.services.setup import setup
from app.services.vector_database import get_chroma_client

logger = logging.getLogger(__name__)


def reset_database() -> None:
    Base.metadata.drop_all(bind=engine)
    logger.info("Dropped all database tables")


def reset_vector_database() -> None:
    client = get_chroma_client()
    names = {getattr(c, "name", c) for c in client.list_collections()}
    if Config.CHROMA_COLLECTION in names:
        client.delete_collection(Config.CHROMA_COLLECTION)
        logger.info('Deleted Chroma collection "%s"', Config.CHROMA_COLLECTION)
    else:
        logger.info('Chroma collection "%s" did not exist', Config.CHROMA_COLLECTION)


def clear_directory(directory: Path) -> None:
    """Delete everything inside the directory, keeping the directory."""
    if not directory.is_dir():
        return
    removed = 0
    for entry in directory.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
        removed += 1
    logger.info("Removed %d item(s) from %s", removed, directory)


def reset_storage() -> None:
    # HTML_DIR is inside STORAGE_DIR by default, but may be set elsewhere
    clear_directory(Config.HTML_DIR)
    clear_directory(Config.STORAGE_DIR)


def reset_redis() -> None:
    """Clear queued Celery tasks and stored results. Skipped with a warning
    if Redis is not reachable, since the seed runs without it."""
    try:
        client = redis.Redis.from_url(Config.REDIS_URL, socket_connect_timeout=2)
        client.flushdb()
        logger.info("Cleared Redis database at %s", Config.REDIS_URL)
    except redis.exceptions.ConnectionError:
        logger.warning("Redis not reachable at %s; skipped", Config.REDIS_URL)


def reset() -> None:
    if Config.ENVIRONMENT == "production":
        raise RuntimeError("Refusing to reset a production server")

    reset_database()
    reset_vector_database()
    reset_storage()
    reset_redis()

    # Empty tables and the default admin, as on first start
    setup()
    logger.info("Reset complete")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--yes", "-y", action="store_true", help="don't ask first")
    args = parser.parse_args()

    if not args.yes:
        answer = input(
            f"This deletes ALL data ({Config.DATABASE_URL}, {Config.CHROMA_DIR}, "
            f"{Config.STORAGE_DIR}, Redis). Continue? [y/N] "
        )
        if answer.strip().lower() not in {"y", "yes"}:
            print("Aborted")
            return

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    reset()


if __name__ == "__main__":
    main()
