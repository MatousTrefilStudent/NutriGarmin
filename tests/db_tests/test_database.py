import asyncio
from unittest.mock import MagicMock

import pytest
from sqlalchemy import MetaData, create_engine, inspect
from sqlalchemy.orm import Session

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
