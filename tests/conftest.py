from collections.abc import Iterator

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from db import models
from db.database import get_db
from main import app
from security import get_current_user, hash_password


@pytest.fixture(autouse=True)
def auth_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-signing-secret-that-is-at-least-32-bytes")
    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))


@pytest.fixture
def auth_db_session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    test_session = sessionmaker(bind=engine, autoflush=False)()
    try:
        yield test_session
    finally:
        test_session.close()
        models.Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def authenticated_test_user() -> models.User:
    return models.User(
        id=1,
        username="testuser",
        email="test@example.com",
        hashed_password=hash_password("test-password"),
        role="user",
        age=30,
        height_cm=170,
        weight_kg=70,
        bmr=1600,
    )


@pytest.fixture
def authenticated_client(
    auth_db_session: Session,
    authenticated_test_user: models.User,
) -> Iterator[TestClient]:
    def override_db():
        yield auth_db_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: authenticated_test_user
    client = TestClient(app)
    try:
        yield client
    finally:
        app.dependency_overrides.clear()
        client.close()


@pytest.fixture
def api_client(auth_db_session: Session) -> Iterator[TestClient]:
    def override_db():
        yield auth_db_session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    try:
        yield client
    finally:
        app.dependency_overrides.clear()
        client.close()
