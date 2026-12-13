import asyncio
from unittest.mock import MagicMock

import pytest
from sqlalchemy import MetaData, create_engine, inspect
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from db import database
from db.database import (
    SQLALCHEMY_DATABASE_URL,
    Base,
    SessionLocal,
    engine,
    get_db,
    init_db,
)


def test_database_url_configured():
    """Verify that the database URL is configured for SQLite."""
    assert SQLALCHEMY_DATABASE_URL == "sqlite:///./app.db"
    assert SQLALCHEMY_DATABASE_URL.startswith("sqlite:///")


def test_engine_properties():
    """Verify that SQLAlchemy engine is instantiated with the SQLite dialect."""
    assert engine.dialect.name == "sqlite"
    assert engine.url.database == "./app.db"


def test_session_local_configuration():
    """Verify that SessionLocal creates valid sessions with autocommit and autoflush disabled."""
    assert SessionLocal.kw.get("autocommit") is False
    assert SessionLocal.kw.get("autoflush") is False

    session = SessionLocal()
    try:
        assert isinstance(session, Session)
        assert session.bind == engine
    finally:
        session.close()


def test_base_declarative_metadata():
    """Verify that Base is a declarative base having SQLAlchemy metadata."""
    assert hasattr(Base, "metadata")
    assert isinstance(Base.metadata, MetaData)


def test_app_startup_creates_activity_record_table(monkeypatch):
    from main import app

    test_engine = create_engine("sqlite://")
    monkeypatch.setattr(
        "main.init_db",
        lambda: init_db(test_engine),
    )

    async def start_app():
        async with app.router.lifespan_context(app):
            pass

    try:
        asyncio.run(start_app())

        inspector = inspect(test_engine)
        assert "garmin_aktivita" in inspector.get_table_names()
        assert "garmin_activity_id" in {
            column["name"] for column in inspector.get_columns("garmin_aktivita")
        }
        assert any(
            index["name"] == "uq_user_garmin_activity_id"
            and index["unique"]
            for index in inspector.get_indexes("garmin_aktivita")
        )
    finally:
        test_engine.dispose()


def test_init_db_preserves_prototype_tables_and_creates_auth_schema():
    test_engine = create_engine("sqlite://")
    try:
        with test_engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE user (id INTEGER PRIMARY KEY, username VARCHAR)"
            )
            connection.exec_driver_sql(
                "INSERT INTO user (id, username) VALUES (7, 'prototype')"
            )
            connection.exec_driver_sql(
                "CREATE TABLE activity_record (id INTEGER PRIMARY KEY, user_id INTEGER)"
            )
            connection.exec_driver_sql(
                "INSERT INTO activity_record (id, user_id) VALUES (81, 7)"
            )

        init_db(test_engine)

        inspector = inspect(test_engine)
        assert "legacy_user" in inspector.get_table_names()
        assert "activity_record" in inspector.get_table_names()
        assert "garmin_aktivita" in inspector.get_table_names()
        user_columns = {
            column["name"] for column in inspector.get_columns("user")
        }
        assert {"email", "hashed_password", "role"} <= user_columns
        with test_engine.connect() as connection:
            assert connection.exec_driver_sql(
                "SELECT username FROM legacy_user WHERE id = 7"
            ).scalar_one() == "prototype"
            assert connection.exec_driver_sql(
                "SELECT user_id FROM activity_record WHERE id = 81"
            ).scalar_one() == 7
            assert connection.exec_driver_sql("SELECT COUNT(*) FROM user").scalar_one() == 0
        assert any(
            index["name"] == "uq_user_garmin_activity_id"
            and index["unique"]
            for index in inspector.get_indexes("garmin_aktivita")
        )
    finally:
        test_engine.dispose()


def test_init_db_rebuilds_stale_activity_foreign_key_target():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    try:
        with test_engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE uzivatel (id INTEGER PRIMARY KEY)"
            )
            connection.exec_driver_sql(
                "INSERT INTO uzivatel (id) VALUES (1)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE user ("
                "id INTEGER PRIMARY KEY, username VARCHAR, email VARCHAR NOT NULL, "
                "hashed_password VARCHAR NOT NULL, role VARCHAR NOT NULL, "
                "coach_id INTEGER, age INTEGER, height_cm FLOAT, weight_kg FLOAT, "
                "bmr FLOAT, garmin_email VARCHAR, encrypted_garmin_password VARCHAR)"
            )
            connection.exec_driver_sql(
                "INSERT INTO user "
                "(id, username, email, hashed_password, role) "
                "VALUES (1, 'test', 'test@example.com', 'hash', 'user')"
            )
            connection.exec_driver_sql(
                "CREATE TABLE garmin_aktivita ("
                "id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, "
                "garmin_activity_id INTEGER, date VARCHAR, activity_type VARCHAR, "
                "duration_seconds INTEGER, burned_calories FLOAT, avg_hr INTEGER, "
                "FOREIGN KEY(user_id) REFERENCES uzivatel(id))"
            )
            connection.exec_driver_sql(
                "INSERT INTO garmin_aktivita "
                "(id, user_id, date, activity_type, duration_seconds, burned_calories) "
                "VALUES (9, 1, '2026-12-13', 'Run', 1800, 300)"
            )

        init_db(test_engine)

        inspector = inspect(test_engine)
        foreign_keys = inspector.get_foreign_keys("garmin_aktivita")
        assert foreign_keys[0]["referred_table"] == "user"
        with test_engine.connect() as connection:
            assert connection.exec_driver_sql(
                "SELECT activity_type FROM garmin_aktivita WHERE id = 9"
            ).scalar_one() == "Run"
    finally:
        test_engine.dispose()


def test_get_db_yields_session_and_closes(monkeypatch):
    """Verify get_db generator yields a session and closes it on normal exit."""
    mock_session = MagicMock(spec=Session)
    mock_sessionmaker = MagicMock(return_value=mock_session)
    monkeypatch.setattr(database, "SessionLocal", mock_sessionmaker)

    gen = get_db()
    session = next(gen)
    assert session is mock_session
    mock_session.close.assert_not_called()

    with pytest.raises(StopIteration):
        next(gen)

    mock_session.close.assert_called_once()


def test_get_db_closes_session_on_exception(monkeypatch):
    """Verify get_db generator ensures the session is closed if an exception occurs."""
    mock_session = MagicMock(spec=Session)
    mock_sessionmaker = MagicMock(return_value=mock_session)
    monkeypatch.setattr(database, "SessionLocal", mock_sessionmaker)

    gen = get_db()
    session = next(gen)
    assert session is mock_session

    with pytest.raises(RuntimeError, match="DB operation error"):
        gen.throw(RuntimeError("DB operation error"))

    mock_session.close.assert_called_once()
