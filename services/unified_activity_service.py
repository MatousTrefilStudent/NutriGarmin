from datetime import date

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from db import models
from services.daily_summary import refresh_daily_summary


class UnifiedActivityInput(BaseModel):
    """Canonical activity-log input for manual and synchronized activities."""

    model_config = ConfigDict(str_strip_whitespace=True)

    date: date
    activity_type: str = Field(..., min_length=1)
    seconds_of_duration: int = Field(..., gt=0)
    calories_burned: float = Field(..., ge=0)
    beats_per_minute_average: int | None = Field(default=None, ge=0)
    source: str = Field(..., min_length=1)


def log_unified_activity(
    db: Session,
    item: UnifiedActivityInput,
    user_id: int = 1,
) -> models.ActivityRecord:
    activity_date = item.date.isoformat()

    with db.begin():
        activity = models.ActivityRecord(
            user_id=user_id,
            garmin_activity_id=None,
            date=activity_date,
            activity_type=item.activity_type,
            seconds_of_duration=item.seconds_of_duration,
            calories_burned=item.calories_burned,
            beats_per_minute_average=item.beats_per_minute_average,
        )
        db.add(activity)
        db.flush()
        refresh_daily_summary(db, activity_date, user_id)

    db.refresh(activity)
    return activity
