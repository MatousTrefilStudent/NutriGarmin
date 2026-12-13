from pydantic import BaseModel, ConfigDict, Field
from typing import Optional

# Base schema for Food
class FoodBase(BaseModel):
    date: str
    food_name: str
    grams_of_food: float = Field(..., gt=0)
    calories_consumed: float = Field(..., ge=0)
    grams_of_protein: float = 0.0
    grams_of_carbs: float = 0.0
    grams_of_fat: float = 0.0

# Schema for creating food
class FoodCreate(FoodBase):
    pass

# Schema for reading food (Response Model)
class FoodResponse(FoodBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class ActivityCreate(BaseModel):
    date: str
    activity_type: str
    seconds_of_duration: int
    calories_burned: float
    beats_per_minute_average: Optional[int] = None
    garmin_activity_id: Optional[int] = Field(default=None, gt=0)


class ActivityResponse(ActivityCreate):
    id: int
    model_config = ConfigDict(from_attributes=True)


class UserResponse(BaseModel):
    id: int
    username: str | None = None
    email: str
    role: str
    coach_id: int | None = None
    age: int | None = None
    height_cm: float | None = None
    weight_kg: float | None = None
    bmr: float | None = None

    model_config = ConfigDict(from_attributes=True)