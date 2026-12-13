from datetime import date

import pytest
from garminconnect import GarminConnectAuthenticationError

from data_input.adapters import garmin_sync
from db import models
from main import app


def test_garmin_token_directories_are_isolated_by_user_id(monkeypatch, tmp_path):
    monkeypatch.setattr(garmin_sync.os.path, "expanduser", lambda path: path)

    assert garmin_sync.user_token_dir(17) == "~/.garminconnect/tokens/user_17"
    assert garmin_sync.user_token_dir(42) == "~/.garminconnect/tokens/user_42"


def test_garmin_client_uses_token_before_any_saved_credentials(monkeypatch, tmp_path):
    calls = []

    class FakeGarmin:
        def __init__(self, *credentials):
            calls.append(("construct", credentials))

        def login(self, tokenstore=None):
            calls.append(("login", tokenstore))

    monkeypatch.setattr(garmin_sync, "Garmin", FakeGarmin)
    monkeypatch.setattr(
        garmin_sync, "user_token_dir", lambda user_id: str(tmp_path / str(user_id))
    )
    fallback_calls = []

    def fallback():
        fallback_calls.append(True)
        pytest.fail("Credentials must not be read when the user token works")

    client = garmin_sync.get_garmin_client(7, credentials_loader=fallback)

    assert isinstance(client, FakeGarmin)
    assert calls == [
        ("construct", ()),
        ("login", str(tmp_path / "7")),
    ]
    assert fallback_calls == []


def test_garmin_client_uses_saved_credentials_only_after_token_auth_failure(
    monkeypatch, tmp_path
):
    calls = []

    class FakeGarmin:
        def __init__(self, *credentials):
            calls.append(("construct", credentials))
            self.initial_login = len(calls) == 1

        def login(self, tokenstore=None):
            calls.append(("login", tokenstore))
            if self.initial_login:
                raise GarminConnectAuthenticationError("expired token")

    monkeypatch.setattr(garmin_sync, "Garmin", FakeGarmin)
    monkeypatch.setattr(
        garmin_sync, "user_token_dir", lambda user_id: str(tmp_path / str(user_id))
    )
    credential_reads = []

    def credentials_loader():
        credential_reads.append(True)
        return "athlete@example.com", "garmin-password"

    client = garmin_sync.get_garmin_client(
        9,
        credentials_loader=credentials_loader,
    )

    assert isinstance(client, FakeGarmin)
    assert credential_reads == [True]
    assert calls == [
        ("construct", ()),
        ("login", str(tmp_path / "9")),
        ("construct", ("athlete@example.com", "garmin-password")),
        ("login", str(tmp_path / "9")),
    ]


def test_garmin_sync_persists_activity_and_recalculates_own_summary(
    monkeypatch,
    auth_db_session,
    authenticated_test_user,
    tmp_path,
):
    class FakeGarmin:
        def __init__(self, *credentials):
            pass

        def login(self, tokenstore=None):
            pass

        def get_activities_by_date(self, start_date, end_date):
            return [
                {
                    "activityId": 123,
                    "startTimeLocal": "2026-12-13 08:30:00",
                    "activityType": {"typeKey": "running"},
                    "duration": 1800,
                    "calories": 250,
                    "averageHR": 150,
                }
            ]

    monkeypatch.setattr(garmin_sync, "Garmin", FakeGarmin)
    monkeypatch.setattr(
        garmin_sync, "user_token_dir", lambda user_id: str(tmp_path / str(user_id))
    )
    auth_db_session.add(
        models.FoodEntry(
            user_id=1,
            date="2026-12-13",
            food_name="Breakfast",
            grams_of_food=100,
            calories_consumed=400,
        )
    )
    auth_db_session.add(
        models.ActivityRecord(
            user_id=2,
            date="2026-12-13",
            activity_type="other user",
            seconds_of_duration=60,
            calories_burned=999,
        )
    )
    auth_db_session.commit()

    results = garmin_sync.sync_garmin_data(
        auth_db_session,
        authenticated_test_user,
        "2026-12-13",
        "2026-12-13",
    )

    activity = (
        auth_db_session.query(models.ActivityRecord)
        .filter_by(user_id=1)
        .one()
    )
    summary = (
        auth_db_session.query(models.DailySummary)
        .filter_by(user_id=1, date="2026-12-13")
        .one()
    )
    assert activity.date == date(2026, 12, 13).isoformat()
    assert activity.garmin_activity_id == 123
    assert summary.calories_consumed == 400
    assert summary.calories_burned == 250
    assert summary.calories_net_balance == 150
    assert results[0]["duplicate"] is False
    assert auth_db_session.query(models.ActivityRecord).filter_by(user_id=2).one().calories_burned == 999


def test_garmin_endpoints_are_registered():
    paths = app.openapi()["paths"]

    assert "post" in paths["/api/garmin/connect"]
    assert "post" in paths["/api/garmin/sync"]
    assert "security" in paths["/api/garmin/sync"]["post"]
