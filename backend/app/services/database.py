from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from app.config import Config

# Log every SQL statement only while developing. Off everywhere else, since
# the log includes parameter values such as password hashes.
engine = create_engine(
    Config.DATABASE_URL, echo=Config.ENVIRONMENT == "development"
)

if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def _enable_wal(dbapi_connection, _connection_record):
        """WAL mode lets the API read while the worker writes (and the other
        way round); without it a write locks readers out too. The setting is
        stored in the database file, so this only changes it once."""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    with SessionLocal() as db:
        yield db
