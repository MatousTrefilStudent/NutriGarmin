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

    _rebuild_tables_with_stale_user_foreign_keys(bind)


def _rebuild_tables_with_stale_user_foreign_keys(bind: Engine) -> None:
    from db import models

    table_specs = (
        (
            models.FoodEntry,
            "zaznam_stravy",
            "INSERT INTO zaznam_stravy "
            "(id, user_id, date, food_name, amount_g, calories_kcal, protein_g, carbs_g, fat_g) "
            "SELECT id, user_id, date, food_name, amount_g, calories_kcal, protein_g, carbs_g, fat_g "
            "FROM zaznam_stravy_pre_migration "
            "WHERE EXISTS (SELECT 1 FROM user WHERE user.id = zaznam_stravy_pre_migration.user_id)",
        ),
        (
            models.ActivityRecord,
            "garmin_aktivita",
            "INSERT INTO garmin_aktivita "
            "(id, user_id, garmin_activity_id, date, activity_type, duration_seconds, "
            "burned_calories, avg_hr) "
            "SELECT id, user_id, garmin_activity_id, date, activity_type, duration_seconds, "
            "burned_calories, avg_hr FROM garmin_aktivita_pre_migration "
            "WHERE EXISTS (SELECT 1 FROM user WHERE user.id = garmin_aktivita_pre_migration.user_id)",
        ),
        (
            models.DailySummary,
            "denni_souhrn",
            "INSERT INTO denni_souhrn "
            "(id, user_id, date, total_intake_kcal, total_burned_kcal, net_balance_kcal) "
            "SELECT id, user_id, date, total_intake_kcal, total_burned_kcal, net_balance_kcal "
            "FROM denni_souhrn_pre_migration "
            "WHERE EXISTS (SELECT 1 FROM user WHERE user.id = denni_souhrn_pre_migration.user_id)",
        ),
    )

    stale_tables: list[str] = []
    inspector = inspect(bind)
    for _model, table_name, _copy_sql in table_specs:
        if table_name not in inspector.get_table_names():
            continue
        foreign_keys = inspector.get_foreign_keys(table_name)
        if any(
            foreign_key["referred_table"] not in (None, "user")
            for foreign_key in foreign_keys
            if foreign_key["constrained_columns"] == ["user_id"]
        ):
            stale_tables.append(table_name)

    if not stale_tables:
        return

    with bind.connect() as connection:
        connection.commit()
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
        transaction = connection.begin()
        try:
            for table_name in stale_tables:
                copy_sql = next(
                    copy_sql
                    for _model, name, copy_sql in table_specs
                    if name == table_name
                )
                temporary_name = f"{table_name}_pre_migration"
                table_model = next(
                    model
                    for model, name, _copy_sql in table_specs
                    if name == table_name
                )
                old_indexes = inspect(bind).get_indexes(table_name)

                connection.exec_driver_sql(
                    f'ALTER TABLE "{table_name}" RENAME TO "{temporary_name}"'
                )
                for index in old_indexes:
                    index_name = index["name"]
                    if index_name:
                        connection.exec_driver_sql(
                            f'DROP INDEX IF EXISTS "{index_name}"'
                        )
                table_model.__table__.create(bind=connection, checkfirst=True)
                connection.exec_driver_sql(copy_sql)
                connection.exec_driver_sql(f'DROP TABLE "{temporary_name}"')
            transaction.commit()
        except Exception:
            transaction.rollback()
            raise
        finally:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")