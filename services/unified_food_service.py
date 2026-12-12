from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from db import models


class UnifiedFoodInput(BaseModel):
    """Canonical food-log input; nutrient values are always per 100 grams."""

    model_config = ConfigDict(str_strip_whitespace=True)

    date: date
    food_name: str = Field(..., min_length=1)
    source: str = Field(..., min_length=1)
    amount_g: float = Field(..., gt=0)
    calories_kcal_100g: float = Field(..., ge=0)
    protein_g_100g: float = Field(..., ge=0)
    carbs_g_100g: float = Field(..., ge=0)
    fat_g_100g: float = Field(..., ge=0)


def log_unified_food(
    db: Session, item: UnifiedFoodInput, user_id: int = 1
) -> models.FoodEntry:
    ratio = item.amount_g / 100.0
    food_date = item.date.isoformat()

    with db.begin():
        food_entry = models.FoodEntry(
            user_id=user_id,
            date=food_date,
            food_name=item.food_name,
            grams_of_food=item.amount_g,
            calories_consumed=_round_portion(item.calories_kcal_100g, ratio),
            grams_of_protein=_round_portion(item.protein_g_100g, ratio),
            grams_of_carbs=_round_portion(item.carbs_g_100g, ratio),
            grams_of_fat=_round_portion(item.fat_g_100g, ratio),
        )
        db.add(food_entry)
        db.flush()

        total_intake = (
            db.query(func.coalesce(func.sum(models.FoodEntry.calories_consumed), 0.0))
            .filter(
                models.FoodEntry.user_id == user_id,
                models.FoodEntry.date == food_date,
            )
            .scalar()
        )
        total_burned = (
            db.query(func.coalesce(func.sum(models.ActivityRecord.calories_burned), 0.0))
            .filter(
                models.ActivityRecord.user_id == user_id,
                models.ActivityRecord.date == food_date,
            )
            .scalar()
        )
        summary = (
            db.query(models.DailySummary)
            .filter(
                models.DailySummary.user_id == user_id,
                models.DailySummary.date == food_date,
            )
            .one_or_none()
        )
        if summary is None:
            summary = models.DailySummary(
                user_id=user_id,
                date=food_date,
                calories_consumed=total_intake,
                calories_burned=total_burned,
                calories_net_balance=total_intake - total_burned,
            )
            db.add(summary)
        else:
            summary.calories_consumed = total_intake
            summary.calories_net_balance = (
                total_intake - (summary.calories_burned or 0.0)
            )

    db.refresh(food_entry)
    return food_entry


def _round_portion(value_per_100g: float, ratio: float) -> float:
    value = Decimal(str(value_per_100g)) * Decimal(str(ratio))
    return float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
