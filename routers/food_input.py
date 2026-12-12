from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from adapters.food_providers import (
    FoodDatabaseAggregator,
    FoodProvidersUnavailable,
)
from db.database import get_db
from schemas.food_input import (
    FoodFromDatabaseInput,
    FoodItemPer100g,
    FoodLogResponse,
    ManualFoodInput,
)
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


@router.post("/from-db", response_model=FoodLogResponse, status_code=201)
def log_food_from_database(
    payload: FoodFromDatabaseInput,
    db: Session = Depends(get_db),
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
    return _log_food(db, item)


@router.post("/manual", response_model=FoodLogResponse, status_code=201)
def log_manual_food(
    payload: ManualFoodInput,
    db: Session = Depends(get_db),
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
    return _log_food(db, item)


def _log_food(db: Session, item: UnifiedFoodInput) -> FoodLogResponse:
    entry = log_unified_food(db, item)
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
