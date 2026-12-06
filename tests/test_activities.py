import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from db import models
from main import app, read_activities, read_activity


def test_activity_read_endpoints_return_sorted_list_and_detail():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as session:
        for day, activity_type in [
            ("2026-10-17", "older"),
            ("2026-10-18", "first today"),
            ("2026-10-18", "second today"),
            ("2026-10-18", "third today"),
            ("2026-10-18", "fourth today"),
            ("2026-10-19", "newest"),
            ("2026-10-19", "newest last"),
        ]:
            session.add(
                models.ActivityRecord(
                    user_id=1,
                    date=day,
                    activity_type=activity_type,
                    seconds_of_duration=1800,
                    calories_burned=250,
                    beats_per_minute_average=150,
                )
            )
        session.commit()

        recent = read_activities(limit=5, db=session)
        all_activities = read_activities(limit=None, db=session)
        activity = read_activity(recent[0].id, db=session)

        assert [item.activity_type for item in recent] == [
            "newest last",
            "newest",
            "fourth today",
            "third today",
            "second today",
        ]
        assert len(all_activities) == 7
        assert activity.activity_type == "newest last"
        assert activity.beats_per_minute_average == 150

    assert "/api/activities" in app.openapi()["paths"]
    assert "/api/activities/{activity_id}" in app.openapi()["paths"]


def test_activity_detail_endpoint_returns_not_found_for_unknown_activity():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as session:
        with pytest.raises(HTTPException) as error:
            read_activity(999, db=session)
        assert error.value.status_code == 404
