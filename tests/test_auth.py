from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException

from db import models
from security import decrypt_garmin_password, encrypt_garmin_password, require_role


def test_register_issues_user_role_token_and_initial_bmr(api_client):
    response = api_client.post(
        "/api/auth/register",
        json={
            "username": "alice",
            "email": "alice@example.com",
            "password": "correct-horse",
            "age": 30,
            "height_cm": 170,
            "weight_kg": 65,
            "role": "admin",
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["role"] == "user"
    assert data["user"]["bmr"] == 1567.5
    assert "hashed_password" not in data["user"]
    claims = jwt.decode(
        data["access_token"],
        "test-signing-secret-that-is-at-least-32-bytes",
        algorithms=["HS256"],
    )
    assert claims["sub"] == str(data["user"]["id"])
    assert claims["role"] == "user"

    profile = api_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert profile.status_code == 200
    assert profile.json()["email"] == "alice@example.com"


def test_register_rejects_duplicate_email_and_login_accepts_username(api_client):
    registration = {
        "username": "alice",
        "email": "alice@example.com",
        "password": "correct-horse",
        "age": 30,
        "height_cm": 170,
        "weight_kg": 65,
    }
    assert api_client.post("/api/auth/register", json=registration).status_code == 201
    duplicate = {**registration, "username": "alice2", "email": "ALICE@example.com"}
    assert api_client.post("/api/auth/register", json=duplicate).status_code == 409

    login = api_client.post(
        "/api/auth/login",
        json={"identifier": "alice", "password": "correct-horse"},
    )
    assert login.status_code == 200
    assert login.json()["role"] == "user"
    email_login = api_client.post(
        "/api/auth/login",
        json={"identifier": "ALICE@example.com", "password": "correct-horse"},
    )
    assert email_login.status_code == 200


def test_personal_activity_queries_and_mutations_are_user_scoped(
    authenticated_client,
    auth_db_session,
):
    auth_db_session.add_all(
        [
            models.ActivityRecord(
                user_id=1,
                date="2026-12-13",
                activity_type="mine",
                seconds_of_duration=600,
                calories_burned=50,
            ),
            models.ActivityRecord(
                user_id=2,
                date="2026-12-13",
                activity_type="other",
                seconds_of_duration=600,
                calories_burned=50,
            ),
        ]
    )
    auth_db_session.commit()
    other_activity = (
        auth_db_session.query(models.ActivityRecord)
        .filter_by(user_id=2)
        .one()
    )

    response = authenticated_client.get("/api/activities")
    assert response.status_code == 200
    assert [activity["activity_type"] for activity in response.json()] == ["mine"]

    detail = authenticated_client.get(f"/api/activities/{other_activity.id}")
    assert detail.status_code == 404
    deletion = authenticated_client.delete(f"/api/activities/{other_activity.id}")
    assert deletion.status_code == 404
    assert auth_db_session.query(models.ActivityRecord).count() == 2


def test_personal_food_queries_hide_other_users(authenticated_client, auth_db_session):
    auth_db_session.add_all(
        [
            models.FoodEntry(
                user_id=1,
                date="2026-12-13",
                food_name="Mine",
                grams_of_food=100,
                calories_consumed=100,
            ),
            models.FoodEntry(
                user_id=2,
                date="2026-12-13",
                food_name="Other",
                grams_of_food=100,
                calories_consumed=200,
            ),
        ]
    )
    auth_db_session.commit()

    response = authenticated_client.get("/api/food/entries")
    assert response.status_code == 200
    assert [entry["food_name"] for entry in response.json()] == ["Mine"]


def test_authenticated_food_and_activity_writes_persist_under_token_user(
    api_client,
    auth_db_session,
):
    registration = api_client.post(
        "/api/auth/register",
        json={
            "username": "writer",
            "email": "writer@example.com",
            "password": "correct-horse",
            "age": 31,
            "height_cm": 175,
            "weight_kg": 72,
        },
    )
    token = registration.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    food_response = api_client.post(
        "/api/food/manual",
        headers=headers,
        json={
            "date": "2026-12-13",
            "food_name": "Lunch",
            "amount_g": 100,
            "calories_kcal_100g": 200,
            "protein_g_100g": 10,
            "carbs_g_100g": 20,
            "fat_g_100g": 5,
        },
    )
    activity_response = api_client.post(
        "/api/activity/manual",
        headers=headers,
        json={
            "date": "2026-12-13",
            "activity_type": "Run",
            "seconds_of_duration": 1800,
            "calories_burned": 250,
        },
    )

    assert food_response.status_code == 201
    assert activity_response.status_code == 201
    saved_user_id = registration.json()["user"]["id"]
    assert (
        auth_db_session.query(models.FoodEntry)
        .one()
        .user_id
        == saved_user_id
    )
    assert (
        auth_db_session.query(models.ActivityRecord)
        .one()
        .user_id
        == saved_user_id
    )
    summary = auth_db_session.query(models.DailySummary).one()
    assert summary.user_id == saved_user_id
    assert summary.calories_consumed == 200
    assert summary.calories_burned == 250


def test_garmin_password_encryption_round_trips():
    encrypted = encrypt_garmin_password("garmin-secret")

    assert encrypted != "garmin-secret"
    assert decrypt_garmin_password(encrypted) == "garmin-secret"


def test_personal_endpoints_reject_missing_bearer_token(api_client):
    response = api_client.get("/api/activities")

    assert response.status_code == 401


def test_personal_endpoints_reject_invalid_bearer_token(api_client):
    response = api_client.get(
        "/api/activities",
        headers={"Authorization": "Bearer not-a-jwt"},
    )

    assert response.status_code == 401


def test_current_user_rejects_token_without_role_claim(api_client):
    token = jwt.encode(
        {
            "sub": "1",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        "test-signing-secret-that-is-at-least-32-bytes",
        algorithm="HS256",
    )
    response = api_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_require_role_blocks_users_without_allowed_role(authenticated_test_user):
    admin_only = require_role(["admin"])

    with pytest.raises(HTTPException) as error:
        admin_only(current_user=authenticated_test_user)

    assert error.value.status_code == 403
