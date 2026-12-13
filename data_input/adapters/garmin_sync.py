import os
import shutil
from collections.abc import Callable
from datetime import datetime

from garminconnect import Garmin, GarminConnectAuthenticationError
from sqlalchemy.orm import Session

from data_input import unified_activity_service
from data_input.unified_activity_service import UnifiedActivityData
from db import models
from services.daily_summary import refresh_daily_summary

CredentialsLoader = Callable[[], tuple[str, str] | None]


def user_token_dir(user_id: int) -> str:
    return os.path.expanduser(f"~/.garminconnect/tokens/user_{user_id}")


def connect_garmin(email: str, password: str, user_id: int) -> None:
    token_dir = user_token_dir(user_id)
    os.makedirs(token_dir, exist_ok=True)
    Garmin(email, password).login(tokenstore=token_dir)


def disconnect_garmin(user_id: int) -> None:
    token_dir = user_token_dir(user_id)
    if os.path.isdir(token_dir):
        shutil.rmtree(token_dir)


def get_garmin_client(
    user_id: int,
    credentials_loader: CredentialsLoader | None = None,
) -> Garmin:
    token_dir = user_token_dir(user_id)
    os.makedirs(token_dir, exist_ok=True)
    client = Garmin()
    try:
        client.login(tokenstore=token_dir)
        return client
    except GarminConnectAuthenticationError:
        if credentials_loader is None:
            raise

    credentials = credentials_loader()
    if credentials is None:
        raise GarminConnectAuthenticationError(
            "Garmin token is expired and no saved credentials are available"
        )
    email, password = credentials
    client = Garmin(email, password)
    client.login(tokenstore=token_dir)
    return client


def sync_garmin_data(
    db: Session,
    current_user: models.User,
    date_start: str,
    date_end: str,
    credentials_loader: CredentialsLoader | None = None,
) -> list[dict[str, object]]:
    client = get_garmin_client(current_user.id, credentials_loader)
    activities = client.get_activities_by_date(date_start, date_end)
    results: list[dict[str, object]] = []

    for data in activities:
        start_time_local = data.get("startTimeLocal") or date_start
        if isinstance(start_time_local, str):
            activity_date = datetime.fromisoformat(
                start_time_local.replace(" ", "T")
            ).date()
        else:
            activity_date = start_time_local.date()

        raw_duration = data.get("duration")
        raw_calories = data.get("calories")
        activity_type_data = data.get("activityType")
        activity = UnifiedActivityData(
            date=activity_date,
            activity_type=(
                activity_type_data.get("typeKey", "unknown")
                if isinstance(activity_type_data, dict)
                else "unknown"
            ),
            seconds_of_duration=(
                round(float(raw_duration)) if raw_duration is not None else 0
            ),
            calories_burned=(
                float(raw_calories) if raw_calories is not None else 0.0
            ),
            beats_per_minute_average=_average_heart_rate(data),
        )
        garmin_id = (
            int(data["activityId"]) if data.get("activityId") is not None else None
        )
        saved = unified_activity_service.save_activity_to_db(
            activity,
            db_session=db,
            user_id=current_user.id,
            garmin_activity_id=garmin_id,
        )
        if saved is not None:
            refresh_daily_summary(db, saved.date, user_id=current_user.id)
            db.commit()
        results.append(
            {
                "data": activity.model_dump(mode="json"),
                "activity_id": saved.id if saved is not None else None,
                "duplicate": saved is None,
            }
        )
    return results


def _average_heart_rate(data: dict[str, object]) -> int | None:
    value = data.get("averageHR") or data.get("avgHR") or data.get(
        "averageHeartRate"
    )
    return round(float(value)) if value is not None else None
