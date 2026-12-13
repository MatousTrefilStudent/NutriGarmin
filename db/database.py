from collections.abc import Generator

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

# Database file location (creates app.db in the root folder)
SQLALCHEMY_DATABASE_URL = "sqlite:///./app.db"

# connect_args={"check_same_thread": False} is required for SQLite with FastAPI
engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)


@event.listens_for(engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


# Session factory for DB transactions
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base class for ORM models
Base = declarative_base()

# FastAPI dependency to inject DB sessions into route handlers
def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(bind: Engine = engine) -> None:
    from db import models

    inspector = inspect(bind)
    if "user" in inspector.get_table_names():
        existing_columns = {
            column["name"] for column in inspector.get_columns("user")
        }
        required_columns = {
            "email",
            "hashed_password",
            "role",
            "coach_id",
            "garmin_email",
            "encrypted_garmin_password",
        }
        if not required_columns.issubset(existing_columns):
            if "legacy_user" in inspector.get_table_names():
                raise RuntimeError(
                    "Legacy user table migration was already applied; inspect the database"
                )
            legacy_index_names = [
                index["name"] for index in inspector.get_indexes("user")
            ]
            with bind.begin() as connection:
                # Keep prototype data isolated instead of assigning it to the first signup.
                connection.exec_driver_sql(
                    'ALTER TABLE "user" RENAME TO "legacy_user"'
                )
                for index_name in legacy_index_names:
                    connection.exec_driver_sql(
                        f'DROP INDEX IF EXISTS "{index_name}"'
                    )

    models.Base.metadata.create_all(bind=bind)