from datetime import date

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
try:
    from db import models, schemas
except ImportError:
    import models, schemas


def create_food_entry(db: Session, food: schemas.FoodCreate, user_id: int):
    """Inserts a new food entry into zaznam_stravy."""
    db_food = models.FoodEntry(
        user_id=user_id,
        date=food.date,
        food_name=food.food_name,
        grams_of_food=food.grams_of_food,
        calories_consumed=food.calories_consumed,
        grams_of_protein=food.grams_of_protein,
        grams_of_carbs=food.grams_of_carbs,
        grams_of_fat=food.grams_of_fat
    )
    db.add(db_food)
    db.commit()
    db.refresh(db_food)
    return db_food


def get_food_entries_by_date(db: Session, date_str: str, user_id: int):
    """Retrieves all food entries for a specific day."""
    return db.query(models.FoodEntry).filter(
        models.FoodEntry.user_id == user_id,
        models.FoodEntry.date == date_str
    ).all()


def create_activity_record(db: Session, activity: schemas.ActivityCreate, user_id: int):
    """Inserts a new activity record into zaznam_aktivity."""
    if activity.garmin_activity_id is not None:
        existing_activity = db.query(models.ActivityRecord).filter(
            models.ActivityRecord.user_id == user_id,
            models.ActivityRecord.garmin_activity_id == activity.garmin_activity_id
        ).first()
        if existing_activity is not None:
            return None

    db_activity = models.ActivityRecord(
        user_id=user_id,
        garmin_activity_id=activity.garmin_activity_id,
        date=activity.date,
        activity_type=activity.activity_type,
        seconds_of_duration=activity.seconds_of_duration,
        calories_burned=activity.calories_burned,
        beats_per_minute_average=activity.beats_per_minute_average
    )
    db.add(db_activity)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if activity.garmin_activity_id is not None:
            existing_activity = db.query(models.ActivityRecord).filter(
                models.ActivityRecord.user_id == user_id,
                models.ActivityRecord.garmin_activity_id == activity.garmin_activity_id
            ).first()
            if existing_activity is not None:
                return None
        raise
    db.refresh(db_activity)
    return db_activity

def get_activity_records_by_date(db: Session, date_str: str, user_id: int):
    """Retrieves all activity records for a specific day."""
    return db.query(models.ActivityRecord).filter(
        models.ActivityRecord.user_id == user_id,
        models.ActivityRecord.date == date_str
    ).all()


def get_activity_records(db: Session, user_id: int, limit: int | None = None):
    """Retrieves a user's activities from newest to oldest."""
    query = db.query(models.ActivityRecord).filter(
        models.ActivityRecord.user_id == user_id
    ).order_by(
        models.ActivityRecord.date.desc(),
        models.ActivityRecord.id.desc()
    )
    if limit is not None:
        query = query.limit(limit)
    return query.all()


def get_activity_record(db: Session, activity_id: int, user_id: int):
    """Retrieves a user's activity by its ID."""
    return db.query(models.ActivityRecord).filter(
        models.ActivityRecord.user_id == user_id,
        models.ActivityRecord.id == activity_id
    ).first()
