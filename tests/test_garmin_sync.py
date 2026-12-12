from datetime import date
import pytest
from pydantic import ValidationError

from data_input.adapters import garmin_sync


"""@pytest.mark.skip(reason="Manual interactive test: requires stdin via pytest -s")
def test_garmin_connect_login_succeeds(monkeypatch, capsys):
    Needs to be run manually using: .\venv\Scripts\python.exe -m pytest -s tests\test_garmin_sync.py::test_garmin_connect_login_succeeds
    print("inputing")
    email = input("Garmin Connect email: ")
    password = input("Garmin Connect password: ")

    activities = [
        {
            "startTimeLocal": "2026-10-17T08:30:00",
            "activityType": {"typeKey": "running"},
            "duration": 1800,
            "calories": 250,
        }
    ]
    sync_results = []

    def get_activities_by_date(_client, start_date, end_date):
        assert (start_date, end_date) == ("2026-10-17", "2026-10-17")
        return activities

    monkeypatch.setattr(
        garmin_sync.Garmin,
        "get_activities_by_date",
        get_activities_by_date,
    )


    garmin_sync.sync_garmin_data(email, password)

    output = capsys.readouterr().out
    assert "Connecting to Garmin Connect..." in output
    assert "Login successful!" in output
    assert str(activities[0]) in output
    assert "activity_type='running'" in output
"""
""".\venv\Scripts\python.exe -m pytest -s tests\test_garmin_sync.py::test_garmin_connect_login_succeeds"""
""""""
"""passed 25.10.2026"""

def test_garmin_activity_input_parses_date():
    activity = garmin_sync.GarminActivityInput(
        date="2026-10-17",
        activity_type="running",
        seconds_of_duration=1800,
        calories_burned=250,
    )

    assert activity.date == date(2026, 10, 17)
    assert activity.activity_type == "running"
    assert activity.seconds_of_duration == 1800
    assert activity.calories_burned == 250


def test_garmin_activity_input_rejects_invalid_date():
    with pytest.raises(ValidationError):
        garmin_sync.GarminActivityInput(
            date="not-a-date",
            activity_type="running",
            seconds_of_duration=1800,
            calories_burned=250,
        )


def test_add_garmin_activity_returns_input_and_saves_it(monkeypatch):
    activity = garmin_sync.GarminActivityInput(
        date=date(2026, 10, 17),
        activity_type="running",
        seconds_of_duration=1800,
        calories_burned=250,
    )
    saved_activities = []

    def save_activity(saved_activity, garmin_activity_id=None):
        saved_activities.append(saved_activity)
        return object()

    monkeypatch.setattr(
        garmin_sync.unified_activity_service,
        "save_activity_to_db",
        save_activity,
    )

    response = garmin_sync.add_garmin_activity(activity)

    assert response["message"] == "Garmin activity added successfully"
    assert response["data"] == activity.model_dump()
    assert saved_activities == [activity]


def test_sync_garmin_data_logs_in_and_maps_activities(monkeypatch):
    activities = [
        {
            "activityId": 123456,
            "startTimeLocal": "2026-10-17 19:14:02",
            "activityType": {"typeKey": "running"},
            "duration": 9022.275390625,
            "calories": 250,
        },
        {},
    ]
    client_calls = []
    persisted_activities = []

    class FakeGarmin:
        def __init__(self, email, password):
            client_calls.append(("init", email, password))

        def login(self, tokenstore=None):
            client_calls.append(("login", tokenstore))

        def get_activities_by_date(self, start_date, end_date):
            client_calls.append(("get_activities_by_date", start_date, end_date))
            return activities

    monkeypatch.setattr(garmin_sync, "Garmin", FakeGarmin)

    def save_activity(activity, garmin_activity_id=None):
        persisted_activities.append((activity, garmin_activity_id))
        return object()

    monkeypatch.setattr(
        garmin_sync.unified_activity_service,
        "save_activity_to_db",
        save_activity,
    )

    sync_results = garmin_sync.sync_garmin_data("user@example.com", "secret")

    assert client_calls == [
        ("init", "user@example.com", "secret"),
        ("login", garmin_sync.TOKEN_DIR),
        ("get_activities_by_date", "2026-10-17", "2026-10-17"),
    ]
    expected_activities = [
        garmin_sync.GarminActivityInput(
            date=date(2026, 10, 17),
            activity_type="running",
            seconds_of_duration=9022,
            calories_burned=250,
            garmin_activity_id=123456,
        ),
        garmin_sync.GarminActivityInput(
            date=date(2026, 10, 17),
            activity_type="unknown",
            seconds_of_duration=0,
            calories_burned=0,
        ),
    ]
    assert [item["data"] for item in sync_results] == [
        activity.model_dump() for activity in expected_activities
    ]
    assert persisted_activities == [
        (activity, activity.garmin_activity_id) for activity in expected_activities
    ]


def test_sync_garmin_data_propagates_login_errors(monkeypatch):
    class FakeGarmin:
        def __init__(self, email, password):
            pass

        def login(self, tokenstore=None):
            raise RuntimeError("Garmin login failed")

    monkeypatch.setattr(garmin_sync, "Garmin", FakeGarmin)

    with pytest.raises(RuntimeError, match="Garmin login failed"):
        garmin_sync.sync_garmin_data("user@example.com", "secret")


def test_get_garmin_client_uses_dotenv_credentials_and_token_store(monkeypatch):
    client_calls = []

    class FakeGarmin:
        def __init__(self, email, password):
            client_calls.append(("init", email, password))

        def login(self, tokenstore=None):
            client_calls.append(("login", tokenstore))

    monkeypatch.setattr(garmin_sync, "Garmin", FakeGarmin)
    monkeypatch.setenv("GARMIN_EMAIL", "user@example.com")
    monkeypatch.setenv("GARMIN_PASSWORD", "secret")

    client = garmin_sync.get_garmin_client()

    assert isinstance(client, FakeGarmin)
    assert client_calls == [
        ("init", "user@example.com", "secret"),
        ("login", garmin_sync.TOKEN_DIR),
    ]


def test_get_garmin_client_uses_saved_token_without_credentials(monkeypatch):
    client_calls = []

    class FakeGarmin:
        def __init__(self, email, password):
            client_calls.append(("init", email, password))

        def login(self, tokenstore=None):
            client_calls.append(("login", tokenstore))

    monkeypatch.setattr(garmin_sync, "Garmin", FakeGarmin)
    monkeypatch.delenv("GARMIN_EMAIL", raising=False)
    monkeypatch.delenv("GARMIN_PASSWORD", raising=False)

    client = garmin_sync.get_garmin_client()

    assert isinstance(client, FakeGarmin)
    assert client_calls == [
        ("init", None, None),
        ("login", garmin_sync.TOKEN_DIR),
    ]


@pytest.mark.parametrize(
    ("error", "status_code", "message"),
    [
        (
            garmin_sync.GarminConnectTooManyRequestsError("rate limited"),
            429,
            "rate limited",
        ),
        (
            garmin_sync.GarminConnectAuthenticationError("invalid credentials"),
            401,
            "authentication failed",
        ),
    ],
)
def test_sync_activities_returns_specific_garmin_errors(
    monkeypatch, error, status_code, message
):
    def fail_sync(**kwargs):
        raise error

    monkeypatch.setattr(garmin_sync, "sync_garmin_data", fail_sync)

    payload = garmin_sync.GarminSyncRequest(
        email="user@example.com",
        password="secret",
    )

    with pytest.raises(garmin_sync.HTTPException) as exc_info:
        garmin_sync.sync_activities(payload)

    assert exc_info.value.status_code == status_code
    assert message in exc_info.value.detail.lower()


def test_garmin_sync_route_is_registered():
    from main import app
    operation = app.openapi()["paths"]["/api/garmin/sync"]
    assert "post" in operation


def test_sync_activities_endpoint(monkeypatch):
    called = []

    def fake_sync(GARMIN_EMAIL, GARMIN_PASSWORD, date_start, date_end):
        called.append((GARMIN_EMAIL, GARMIN_PASSWORD, date_start, date_end))
        return [{"message": "Garmin activity added successfully", "data": {}}]

    monkeypatch.setattr(garmin_sync, "sync_garmin_data", fake_sync)

    payload = garmin_sync.GarminSyncRequest(
        email="test@example.com",
        password="pass",
        date_start="2026-10-01",
        date_end="2026-10-10",
    )
    result = garmin_sync.sync_activities(payload)

    assert result["status"] == "success"
    assert result["count"] == 1
    assert result["skipped_duplicates"] == 0
    assert called == [("test@example.com", "pass", "2026-10-01", "2026-10-10")]


def test_sync_activities_reports_skipped_duplicates(monkeypatch):
    monkeypatch.setattr(
        garmin_sync,
        "sync_garmin_data",
        lambda **kwargs: [
            {"message": "Garmin activity already exists", "duplicate": True, "data": {}}
        ],
    )

    result = garmin_sync.sync_activities(garmin_sync.GarminSyncRequest())

    assert result["count"] == 0
    assert result["skipped_duplicates"] == 1
    assert result["data"] == []


def test_sync_activities_accepts_empty_credentials_for_saved_token(monkeypatch):
    called = []

    def fake_sync(GARMIN_EMAIL, GARMIN_PASSWORD, date_start, date_end):
        called.append((GARMIN_EMAIL, GARMIN_PASSWORD, date_start, date_end))
        return []

    monkeypatch.setattr(garmin_sync, "sync_garmin_data", fake_sync)

    result = garmin_sync.sync_activities(garmin_sync.GarminSyncRequest())

    assert result["status"] == "success"
    assert called == [(None, None, "2026-10-17", "2026-10-17")]
