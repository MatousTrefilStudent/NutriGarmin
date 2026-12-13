from sqlalchemy import func
from sqlalchemy.orm import Session

from db import models


def refresh_daily_summary(
    db: Session,
    date_str: str,
    user_id: int = 1,
    create_if_missing: bool = True,
) -> None:
    calories_consumed = (
        db.query(func.coalesce(func.sum(models.FoodEntry.calories_consumed), 0.0))
        .filter(
            models.FoodEntry.user_id == user_id,
            models.FoodEntry.date == date_str,
        )
        .scalar()
    )
    calories_burned = (
        db.query(func.coalesce(func.sum(models.ActivityRecord.calories_burned), 0.0))
        .filter(
            models.ActivityRecord.user_id == user_id,
            models.ActivityRecord.date == date_str,
        )
        .scalar()
    )
    summary = (
        db.query(models.DailySummary)
        .filter(
            models.DailySummary.user_id == user_id,
            models.DailySummary.date == date_str,
        )
        .one_or_none()
    )
    if summary is None:
        if not create_if_missing:
            has_food = (
                db.query(models.FoodEntry.id)
                .filter(
                    models.FoodEntry.user_id == user_id,
                    models.FoodEntry.date == date_str,
                )
                .first()
                is not None
            )
            has_activity = (
                db.query(models.ActivityRecord.id)
                .filter(
                    models.ActivityRecord.user_id == user_id,
                    models.ActivityRecord.date == date_str,
                )
                .first()
                is not None
            )
            if not has_food and not has_activity:
                return
        summary = models.DailySummary(user_id=user_id, date=date_str)
        db.add(summary)

    summary.calories_consumed = calories_consumed
    summary.calories_burned = calories_burned
    summary.calories_net_balance = calories_consumed - calories_burned
