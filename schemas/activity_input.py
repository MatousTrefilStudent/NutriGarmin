from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ManualActivityInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    date: date
    activity_type: str = Field(..., min_length=1)
    seconds_of_duration: int = Field(..., gt=0)
    calories_burned: float = Field(..., ge=0)
    beats_per_minute_average: int | None = Field(default=None, ge=0)

    @field_validator("activity_type")
    @classmethod
    def activity_type_must_not_be_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("Název aktivity nesmí být prázdný.")
        return value


class ActivityLogResponse(BaseModel):
    id: int
    date: date
    activity_type: str
    seconds_of_duration: int
    calories_burned: float
    beats_per_minute_average: int | None = None
    source: str
