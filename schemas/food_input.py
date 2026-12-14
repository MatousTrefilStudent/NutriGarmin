from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FoodItemPer100g(BaseModel):
    """Normalized food database result with nutrient values per 100 grams."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1)
    brand: str | None = None
    barcode: str | None = None
    source: str = Field(..., min_length=1)
    calories_kcal_100g: float = Field(..., ge=0)
    protein_g_100g: float = Field(..., ge=0)
    carbs_g_100g: float = Field(..., ge=0)
    fat_g_100g: float = Field(..., ge=0)


class FoodFromDatabaseInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1)
    brand: str | None = None
    barcode: str | None = None
    source: str = Field(..., min_length=1)
    date: date
    amount_g: float = Field(..., gt=0)
    calories_kcal_100g: float = Field(..., ge=0)
    protein_g_100g: float = Field(..., ge=0)
    carbs_g_100g: float = Field(..., ge=0)
    fat_g_100g: float = Field(..., ge=0)


class ManualFoodInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    food_name: str = Field(..., min_length=1)
    date: date
    amount_g: float = Field(..., gt=0)
    calories_kcal_100g: float = Field(..., ge=0)
    protein_g_100g: float = Field(..., ge=0)
    carbs_g_100g: float = Field(..., ge=0)
    fat_g_100g: float = Field(..., ge=0)

    @field_validator("food_name")
    @classmethod
    def food_name_must_not_be_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("Název potraviny nesmí být prázdný.")
        return value


class FoodLogResponse(BaseModel):
    id: int
    date: date
    food_name: str
    amount_g: float
    calories_kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    source: str


class FoodDailySummary(BaseModel):
    date: date
    calories_kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    calories_burned_kcal: float
    net_calories_kcal: float


class FoodCaloriesHistoryDay(BaseModel):
    date: date
    calories_kcal: float
    calories_burned_kcal: float


class RecentFoodEntry(BaseModel):
    id: int
    date: date
    food_name: str
    amount_g: float
    calories_kcal: float


class FoodEntryResponse(RecentFoodEntry):
    protein_g: float
    carbs_g: float
    fat_g: float


class FoodEntryUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    date: date
    food_name: str = Field(..., min_length=1, max_length=200)
    amount_g: float = Field(..., gt=0)
    calories_kcal: float = Field(..., ge=0)
    protein_g: float = Field(..., ge=0)
    carbs_g: float = Field(..., ge=0)
    fat_g: float = Field(..., ge=0)

    @field_validator("food_name")
    @classmethod
    def food_name_must_not_be_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("Název potraviny nesmí být prázdný.")
        return value
