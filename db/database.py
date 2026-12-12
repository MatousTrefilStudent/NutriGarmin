from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Database file location (creates app.db in the root folder)
SQLALCHEMY_DATABASE_URL = "sqlite:///./app.db"

# connect_args={"check_same_thread": False} is required for SQLite with FastAPI
engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)

# Session factory for DB transactions
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base class for ORM models
Base = declarative_base()

# FastAPI dependency to inject DB sessions into route handlers
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(bind: Engine = engine) -> None:
    from db import models

    models.Base.metadata.create_all(bind=bind)
    column_names = {
        column["name"] for column in inspect(bind).get_columns("activity_record")
    }
    if "garmin_activity_id" not in column_names:
        with bind.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE activity_record ADD COLUMN garmin_activity_id INTEGER"
            )

    garmin_activity_index = next(
        index
        for index in models.ActivityRecord.__table__.indexes
        if index.name == "uq_activity_record_garmin_activity_id"
    )
    garmin_activity_index.create(bind=bind, checkfirst=True)