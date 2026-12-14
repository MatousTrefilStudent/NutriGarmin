from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from adapters.food_providers import (
    FoodDatabaseAggregator,
    FoodProvidersUnavailable,
)
from db import models
from db.database import get_db
from security import get_current_user
from schemas.food_input import (
    FoodCaloriesHistoryDay,
    FoodDailySummary,
    FoodEntryResponse,
    FoodEntryUpdate,
    FoodFromDatabaseInput,
    FoodItemPer100g,
    FoodLogResponse,
    ManualFoodInput,
    RecentFoodEntry,
)
from services.daily_summary import refresh_daily_summary
from services.unified_food_service import UnifiedFoodInput, log_unified_food

router = APIRouter(prefix="/api/food", tags=["Food logging"])
food_database = FoodDatabaseAggregator()


@router.get("/search", response_model=list[FoodItemPer100g])
def search_foods(q: str = Query(..., min_length=2, max_length=120)):
    try:
        return food_database.search_by_name(q.strip())
    except FoodProvidersUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Databáze potravin jsou dočasně nedostupné. Zkuste to prosím později.",
        ) from exc


@router.get("/barcode/{barcode}", response_model=FoodItemPer100g)
def search_food_by_barcode(barcode: str):
    try:
        item = food_database.search_by_barcode(barcode.strip())
    except FoodProvidersUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Databáze potravin jsou dočasně nedostupné. Zkuste to prosím později.",
        ) from exc
    if item is None:
        raise HTTPException(
            status_code=404,
            detail="Potravina s tímto čárovým kódem nebyla nalezena.",
        )
    return item


@router.get("/daily-summary", response_model=FoodDailySummary)
def get_food_daily_summary(
    summary_date: date = Query(default_factory=date.today, alias="date"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    date_str = summary_date.isoformat()
    food_totals = (
        db.query(
            func.coalesce(func.sum(models.FoodEntry.calories_consumed), 0.0),
            func.coalesce(func.sum(models.FoodEntry.grams_of_protein), 0.0),
            func.coalesce(func.sum(models.FoodEntry.grams_of_carbs), 0.0),
            func.coalesce(func.sum(models.FoodEntry.grams_of_fat), 0.0),
        )
        .filter(
            models.FoodEntry.user_id == current_user.id,
            models.FoodEntry.date == date_str,
        )
        .one()
    )
    calories_burned = (
        db.query(
            func.coalesce(func.sum(models.ActivityRecord.calories_burned), 0.0)
        )
        .filter(
            models.ActivityRecord.user_id == current_user.id,
            models.ActivityRecord.date == date_str,
        )
        .scalar()
    )
    calories_kcal, protein_g, carbs_g, fat_g = food_totals
    return FoodDailySummary(
        date=summary_date,
        calories_kcal=calories_kcal,
        protein_g=protein_g,
        carbs_g=carbs_g,
        fat_g=fat_g,
        calories_burned_kcal=calories_burned,
        net_calories_kcal=calories_kcal - calories_burned,
    )


@router.get("/calories-history", response_model=list[FoodCaloriesHistoryDay])
def get_food_calories_history(
    start_date: date,
    end_date: date,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if end_date < start_date or (end_date - start_date).days >= 30:
        raise HTTPException(
            status_code=400,
            detail="The date range must be ordered and contain no more than 30 days.",
        )

    start_str = start_date.isoformat()
    end_str = end_date.isoformat()
    calories_by_date = {
        row.date: row.calories
        for row in (
            db.query(
                models.FoodEntry.date.label("date"),
                func.sum(models.FoodEntry.calories_consumed).label("calories"),
            )
            .filter(
                models.FoodEntry.user_id == current_user.id,
                models.FoodEntry.date >= start_str,
                models.FoodEntry.date <= end_str,
            )
            .group_by(models.FoodEntry.date)
            .all()
        )
    }
    burned_by_date = {
        row.date: row.calories
        for row in (
            db.query(
                models.ActivityRecord.date.label("date"),
                func.sum(models.ActivityRecord.calories_burned).label("calories"),
            )
            .filter(
                models.ActivityRecord.user_id == current_user.id,
                models.ActivityRecord.date >= start_str,
                models.ActivityRecord.date <= end_str,
            )
            .group_by(models.ActivityRecord.date)
            .all()
        )
    }

    history = []
    current_date = start_date
    while current_date <= end_date:
        date_str = current_date.isoformat()
        history.append(
            FoodCaloriesHistoryDay(
                date=current_date,
                calories_kcal=calories_by_date.get(date_str, 0),
                calories_burned_kcal=burned_by_date.get(date_str, 0),
            )
        )
        current_date = date.fromordinal(current_date.toordinal() + 1)
    return history


@router.get("/recent", response_model=list[RecentFoodEntry])
def get_recent_food_entries(
    limit: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    entries = (
        db.query(models.FoodEntry)
        .filter(models.FoodEntry.user_id == current_user.id)
        .order_by(models.FoodEntry.date.desc(), models.FoodEntry.id.desc())
        .limit(limit)
        .all()
    )
    return [
        RecentFoodEntry(
            id=entry.id,
            date=entry.date,
            food_name=entry.food_name,
            amount_g=entry.grams_of_food,
            calories_kcal=entry.calories_consumed,
        )
        for entry in entries
    ]


@router.get("/entries", response_model=list[FoodEntryResponse])
def get_food_entries(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    entries = (
        db.query(models.FoodEntry)
        .filter(models.FoodEntry.user_id == current_user.id)
        .order_by(models.FoodEntry.date.desc(), models.FoodEntry.id.desc())
        .all()
    )
    return [_serialize_food_entry(entry) for entry in entries]


@router.get("/entries/{entry_id}", response_model=FoodEntryResponse)
def get_food_entry(
    entry_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    entry = (
        db.query(models.FoodEntry)
        .filter(
            models.FoodEntry.user_id == current_user.id,
            models.FoodEntry.id == entry_id,
        )
        .one_or_none()
    )
    if entry is None:
        raise HTTPException(status_code=404, detail="Food entry not found")
    return _serialize_food_entry(entry)


@router.put("/entries/{entry_id}", response_model=FoodEntryResponse)
def update_food_entry(
    entry_id: int,
    payload: FoodEntryUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    entry = (
        db.query(models.FoodEntry)
        .filter(
            models.FoodEntry.user_id == current_user.id,
            models.FoodEntry.id == entry_id,
        )
        .one_or_none()
    )
    if entry is None:
        raise HTTPException(status_code=404, detail="Food entry not found")

    previous_date = entry.date
    entry.date = payload.date.isoformat()
    entry.food_name = payload.food_name
    entry.grams_of_food = payload.amount_g
    entry.calories_consumed = payload.calories_kcal
    entry.grams_of_protein = payload.protein_g
    entry.grams_of_carbs = payload.carbs_g
    entry.grams_of_fat = payload.fat_g
    db.flush()

    if previous_date == entry.date:
        refresh_daily_summary(db, entry.date, user_id=current_user.id)
    else:
        refresh_daily_summary(
            db, previous_date, user_id=current_user.id, create_if_missing=False
        )
        refresh_daily_summary(db, entry.date, user_id=current_user.id)

    db.commit()
    db.refresh(entry)
    return _serialize_food_entry(entry)


@router.delete("/entries/{entry_id}", status_code=204)
def delete_food_entry(
    entry_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    entry = (
        db.query(models.FoodEntry)
        .filter(
            models.FoodEntry.user_id == current_user.id,
            models.FoodEntry.id == entry_id,
        )
        .one_or_none()
    )
    if entry is None:
        raise HTTPException(status_code=404, detail="Food entry not found")

    entry_date = entry.date
    db.delete(entry)
    db.flush()
    refresh_daily_summary(
        db, entry_date, user_id=current_user.id, create_if_missing=False
    )
    db.commit()
    return Response(status_code=204)


@router.post("/from-db", response_model=FoodLogResponse, status_code=201)
def log_food_from_database(
    payload: FoodFromDatabaseInput,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    item = UnifiedFoodInput(
        date=payload.date,
        food_name=payload.name,
        source=payload.source,
        amount_g=payload.amount_g,
        calories_kcal_100g=payload.calories_kcal_100g,
        protein_g_100g=payload.protein_g_100g,
        carbs_g_100g=payload.carbs_g_100g,
        fat_g_100g=payload.fat_g_100g,
    )
    return _log_food(db, item, current_user.id)


@router.post("/manual", response_model=FoodLogResponse, status_code=201)
def log_manual_food(
    payload: ManualFoodInput,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    item = UnifiedFoodInput(
        date=payload.date,
        food_name=payload.food_name,
        source="Manual",
        amount_g=payload.amount_g,
        calories_kcal_100g=payload.calories_kcal_100g,
        protein_g_100g=payload.protein_g_100g,
        carbs_g_100g=payload.carbs_g_100g,
        fat_g_100g=payload.fat_g_100g,
    )
    return _log_food(db, item, current_user.id)


def _log_food(db: Session, item: UnifiedFoodInput, user_id: int) -> FoodLogResponse:
    entry = log_unified_food(db, item, user_id=user_id)
    return FoodLogResponse(
        id=entry.id,
        date=item.date,
        food_name=entry.food_name,
        amount_g=entry.grams_of_food,
        calories_kcal=entry.calories_consumed,
        protein_g=entry.grams_of_protein,
        carbs_g=entry.grams_of_carbs,
        fat_g=entry.grams_of_fat,
        source=item.source,
    )


def _serialize_food_entry(entry: models.FoodEntry) -> FoodEntryResponse:
    return FoodEntryResponse(
        id=entry.id,
        date=entry.date,
        food_name=entry.food_name,
        amount_g=entry.grams_of_food,
        calories_kcal=entry.calories_consumed,
        protein_g=entry.grams_of_protein,
        carbs_g=entry.grams_of_carbs,
        fat_g=entry.grams_of_fat,
    )
