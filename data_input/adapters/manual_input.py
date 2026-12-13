from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from db import models
from db.database import get_db
from db.schemas import FoodBase
from security import get_current_user

from data_input import unified_activity_service
from services.daily_summary import refresh_daily_summary

# ==========================================
# ROUTER CONFIGURATION
# ==========================================
# Grouping endpoints under '/api/manual' prefix for Swagger UI documentation
router = APIRouter(prefix="/api/manual", tags=["Manual Input"])


# ==========================================
# 1. INPUT REQUEST PAYLOADS (Pydantic Models)
# ==========================================

class ManualActivityInput(unified_activity_service.UnifiedActivityData):
    pass


class ManualFoodInput(FoodBase):
    date: date


# ==========================================
# 2. ADAPTER ENDPOINTS
# ==========================================

@router.post("/activity")
def add_manual_activity(
    activity: ManualActivityInput,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> dict[str, object]:
    """
    Endpoint to add a manual activity entry.
    Backup in case the Garmin API is unavailable. Accepts a JSON payload with activity details.
    """
    saved_activity = unified_activity_service.save_activity_to_db(
        activity,
        db_session=db,
        user_id=current_user.id,
    )
    if saved_activity is not None:
        refresh_daily_summary(
            db, saved_activity.date, user_id=current_user.id
        )
        db.commit()

    return {
        "message": "Manual activity added successfully",
        "data": activity.model_dump(),
    }
