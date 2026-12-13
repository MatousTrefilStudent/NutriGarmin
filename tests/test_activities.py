import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from db import models
from main import app, delete_activity, read_activities, read_activity, update_activity
from schemas.activity_input import ManualActivityInput


def test_activity_read_endpoints_return_sorted_list_and_detail(authenticated_test_user):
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

        recent = read_activities(
            limit=5, db=session, current_user=authenticated_test_user
        )
        all_activities = read_activities(
            limit=None, db=session, current_user=authenticated_test_user
        )
        activity = read_activity(
            recent[0].id, db=session, current_user=authenticated_test_user
        )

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


def test_activity_detail_endpoint_returns_not_found_for_unknown_activity(
    authenticated_test_user,
):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as session:
        with pytest.raises(HTTPException) as error:
            read_activity(999, db=session, current_user=authenticated_test_user)
        assert error.value.status_code == 404


def test_activity_update_and_delete_recalculate_daily_summaries(
    authenticated_test_user,
):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False)
    with session_factory() as session:
        activity = models.ActivityRecord(
            user_id=1,
            date="2026-10-17",
            activity_type="Běh",
            seconds_of_duration=1800,
            calories_burned=300,
            beats_per_minute_average=150,
        )
        session.add_all(
            [
                models.FoodEntry(
                    user_id=1,
                    date="2026-10-17",
                    food_name="Snídaně",
                    grams_of_food=100,
                    calories_consumed=200,
                ),
                models.FoodEntry(
                    user_id=1,
                    date="2026-10-18",
                    food_name="Oběd",
                    grams_of_food=100,
                    calories_consumed=100,
                ),
                activity,
                models.ActivityRecord(
                    user_id=1,
                    date="2026-10-18",
                    activity_type="Chůze",
                    seconds_of_duration=600,
                    calories_burned=50,
                ),
            ]
        )
        session.commit()
        activity_id = activity.id

        updated = update_activity(
            activity_id,
            ManualActivityInput(
                date="2026-10-18",
                activity_type="Cyklistika",
                seconds_of_duration=3600,
                calories_burned=400,
                beats_per_minute_average=140,
            ),
            session,
            current_user=authenticated_test_user,
        )
        assert updated.activity_type == "Cyklistika"
        assert updated.seconds_of_duration == 3600
        assert updated.calories_burned == 400
        assert updated.beats_per_minute_average == 140

        old_summary = session.query(models.DailySummary).filter_by(
            user_id=1, date="2026-10-17"
        ).one()
        new_summary = session.query(models.DailySummary).filter_by(
            user_id=1, date="2026-10-18"
        ).one()
        assert old_summary.calories_consumed == 200
        assert old_summary.calories_burned == 0
        assert old_summary.calories_net_balance == 200
        assert new_summary.calories_consumed == 100
        assert new_summary.calories_burned == 450
        assert new_summary.calories_net_balance == -350

        response = delete_activity(
            activity_id, session, current_user=authenticated_test_user
        )
        assert response.status_code == 204
        session.expire_all()
        with pytest.raises(HTTPException) as error:
            read_activity(
                activity_id, session, current_user=authenticated_test_user
            )
        assert error.value.status_code == 404
        new_summary = session.query(models.DailySummary).filter_by(
            user_id=1, date="2026-10-18"
        ).one()
        assert new_summary.calories_burned == 50
        assert new_summary.calories_net_balance == 50

        with pytest.raises(HTTPException) as error:
            delete_activity(
                activity_id, session, current_user=authenticated_test_user
            )
        assert error.value.status_code == 404
