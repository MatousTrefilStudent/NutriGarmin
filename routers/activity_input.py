from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from db.database import get_db
from schemas.activity_input import ActivityLogResponse, ManualActivityInput
from services.unified_activity_service import UnifiedActivityInput, log_unified_activity


router = APIRouter(prefix="/api/activity", tags=["Activity logging"])


@router.post("/manual", response_model=ActivityLogResponse, status_code=201)
def log_manual_activity(
    payload: ManualActivityInput,
    db: Session = Depends(get_db),
) -> ActivityLogResponse:
    item = UnifiedActivityInput(
        date=payload.date,
        activity_type=payload.activity_type,
        source="Manual",
        seconds_of_duration=payload.seconds_of_duration,
        calories_burned=payload.calories_burned,
        beats_per_minute_average=payload.beats_per_minute_average,
    )
    activity = log_unified_activity(db, item)
    return ActivityLogResponse(
        id=activity.id,
        date=item.date,
        activity_type=activity.activity_type,
        seconds_of_duration=activity.seconds_of_duration,
        calories_burned=activity.calories_burned,
        beats_per_minute_average=activity.beats_per_minute_average,
        source=item.source,
    )
