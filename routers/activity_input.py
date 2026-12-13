from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from garminconnect import (
    GarminConnectAuthenticationError,
    GarminConnectTooManyRequestsError,
)
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from data_input.adapters import garmin_sync
from data_input.unified_activity_service import save_activity_to_db
from db import models
from db.database import get_db
from schemas.activity_input import ActivityLogResponse, ManualActivityInput
from security import (
    decrypt_garmin_password,
    encrypt_garmin_password,
    get_current_user,
)
from services.daily_summary import refresh_daily_summary
from services.unified_activity_service import UnifiedActivityInput, log_unified_activity


router = APIRouter(prefix="/api/activity", tags=["Activity logging"])
garmin_router = APIRouter(prefix="/api/garmin", tags=["Garmin Connect"])


class GarminConnectRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=256)
    save_credentials: bool = False


class GarminSyncRequest(BaseModel):
    date_start: date = Field(default_factory=lambda: date.today())
    date_end: date = Field(default_factory=lambda: date.today())


@router.post("/manual", response_model=ActivityLogResponse, status_code=201)
def log_manual_activity(
    payload: ManualActivityInput,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> ActivityLogResponse:
    item = UnifiedActivityInput(
        date=payload.date,
        activity_type=payload.activity_type,
        source="Manual",
        seconds_of_duration=payload.seconds_of_duration,
        calories_burned=payload.calories_burned,
        beats_per_minute_average=payload.beats_per_minute_average,
    )
    activity = log_unified_activity(db, item, user_id=current_user.id)
    return ActivityLogResponse(
        id=activity.id,
        date=item.date,
        activity_type=activity.activity_type,
        seconds_of_duration=activity.seconds_of_duration,
        calories_burned=activity.calories_burned,
        beats_per_minute_average=activity.beats_per_minute_average,
        source=item.source,
    )


@garmin_router.post("/connect")
def connect_garmin_account(
    payload: GarminConnectRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> dict[str, str | bool]:
    try:
        garmin_sync.connect_garmin(
            payload.email.strip(),
            payload.password,
            current_user.id,
        )
    except GarminConnectTooManyRequestsError as exc:
        raise HTTPException(status_code=429, detail="Garmin Connect rate limited this request") from exc
    except GarminConnectAuthenticationError as exc:
        raise HTTPException(status_code=401, detail="Garmin Connect authentication failed") from exc

    if payload.save_credentials:
        try:
            current_user.garmin_email = payload.email.strip()
            current_user.encrypted_garmin_password = encrypt_garmin_password(
                payload.password
            )
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Garmin credential encryption is not configured",
            ) from exc
    else:
        current_user.garmin_email = None
        current_user.encrypted_garmin_password = None
    db.commit()
    return {"status": "connected", "credentials_saved": payload.save_credentials}


@garmin_router.post("/sync")
def sync_activities(
    payload: GarminSyncRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> dict[str, object]:
    if payload.date_start > payload.date_end:
        raise HTTPException(
            status_code=422,
            detail="date_start must be on or before date_end",
        )

    def saved_credentials() -> tuple[str, str] | None:
        if not current_user.garmin_email or not current_user.encrypted_garmin_password:
            return None
        return (
            current_user.garmin_email,
            decrypt_garmin_password(current_user.encrypted_garmin_password),
        )

    try:
        results = garmin_sync.sync_garmin_data(
            db,
            current_user,
            payload.date_start.isoformat(),
            payload.date_end.isoformat(),
            credentials_loader=saved_credentials,
        )
    except GarminConnectTooManyRequestsError as exc:
        raise HTTPException(
            status_code=429,
            detail="Garmin Connect rate limited this request",
        ) from exc
    except GarminConnectAuthenticationError as exc:
        raise HTTPException(
            status_code=401,
            detail="Garmin Connect authentication failed; reconnect your account",
        ) from exc

    saved = [result for result in results if not result["duplicate"]]
    return {
        "status": "success",
        "count": len(saved),
        "skipped_duplicates": len(results) - len(saved),
        "data": results,
    }


@garmin_router.delete("/connect", status_code=204)
def disconnect_garmin_account(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> None:
    garmin_sync.disconnect_garmin(current_user.id)
    current_user.garmin_email = None
    current_user.encrypted_garmin_password = None
    db.commit()


@garmin_router.post("/activity", status_code=201)
def add_garmin_activity(
    payload: ManualActivityInput,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> dict[str, object]:
    saved = save_activity_to_db(
        payload,
        db_session=db,
        user_id=current_user.id,
    )
    if saved is not None:
        refresh_daily_summary(db, saved.date, user_id=current_user.id)
        db.commit()
    return {
        "message": "Garmin activity added successfully",
        "duplicate": saved is None,
    }
