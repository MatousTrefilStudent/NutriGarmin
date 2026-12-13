from datetime import date

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from db import models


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

        total_intake = (
            db.query(func.coalesce(func.sum(models.FoodEntry.calories_consumed), 0.0))
            .filter(
                models.FoodEntry.user_id == user_id,
                models.FoodEntry.date == activity_date,
            )
            .scalar()
        )
        total_burned = (
            db.query(func.coalesce(func.sum(models.ActivityRecord.calories_burned), 0.0))
            .filter(
                models.ActivityRecord.user_id == user_id,
                models.ActivityRecord.date == activity_date,
            )
            .scalar()
        )
        summary = (
            db.query(models.DailySummary)
            .filter(
                models.DailySummary.user_id == user_id,
                models.DailySummary.date == activity_date,
            )
            .one_or_none()
        )
        if summary is None:
            summary = models.DailySummary(
                user_id=user_id,
                date=activity_date,
                calories_consumed=total_intake,
                calories_burned=total_burned,
                calories_net_balance=total_intake - total_burned,
            )
            db.add(summary)
        else:
            summary.calories_burned = total_burned
            summary.calories_net_balance = (
                (summary.calories_consumed or 0.0) - total_burned
            )

    db.refresh(activity)
    return activity
