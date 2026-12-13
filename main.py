from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from starlette.requests import Request

from data_input.adapters.manual_input import router as manual_input_router
from db import crud, models, schemas

from db.database import get_db, init_db
from routers.activity_input import garmin_router, router as activity_input_router
from routers.auth import router as auth_router
from routers.food_input import router as food_input_router
from schemas.activity_input import ManualActivityInput
from security import get_current_user
from services.daily_summary import refresh_daily_summary


BASE_DIR = Path(__file__).resolve().parent
# Keep the website files in the project's static directory.
STATIC_DIR = BASE_DIR / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="NutriGarmin API", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(manual_input_router)
app.include_router(garmin_router)
app.include_router(activity_input_router)
app.include_router(food_input_router)

# Prevent browsers from caching files during development
@app.middleware("http")
async def disable_cache_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

# Serve CSS, JavaScript, and other files from the static directory.
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# Serve the main page at each supported entry URL.
@app.get("/", response_class=FileResponse)
@app.get("/index.html", response_class=FileResponse)
@app.get("/static/index.html", response_class=FileResponse)
def read_root():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/synchronize", response_class=FileResponse)
def read_synchronize():
    return FileResponse(STATIC_DIR / "synchronize.html")


@app.get("/login", response_class=FileResponse)
def read_login_page():
    return FileResponse(STATIC_DIR / "login.html")


@app.get("/register", response_class=FileResponse)
def read_register_page():
    return FileResponse(STATIC_DIR / "register.html")


@app.get("/synchronize/login", response_class=FileResponse)
def read_synchronize_login():
    return FileResponse(STATIC_DIR / "synchronize_login.html")


@app.get("/synchronize.html")
def redirect_synchronize():
    return RedirectResponse(url="/synchronize")


@app.get("/activities", response_class=FileResponse)
def read_activities_page():
    return FileResponse(STATIC_DIR / "activities.html")


@app.get("/food-logger", response_class=FileResponse)
def read_food_logger_page():
    return FileResponse(STATIC_DIR / "food_logger.html")


@app.get("/foods", response_class=FileResponse)
def read_foods_page():
    return FileResponse(STATIC_DIR / "foods.html")


@app.get("/foods/{food_id}", response_class=FileResponse)
def read_food_page(food_id: int):
    if food_id < 1:
        raise HTTPException(status_code=404, detail="Food entry not found")
    return FileResponse(STATIC_DIR / "food.html")


@app.get("/activities/{activity_id}", response_class=FileResponse)
def read_activity_page(activity_id: int):
    if activity_id < 1:
        raise HTTPException(status_code=404, detail="Activity not found")
    return FileResponse(STATIC_DIR / "activity.html")


@app.get("/api/activities", response_model=list[schemas.ActivityResponse])
def read_activities(
    limit: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    return crud.get_activity_records(db, user_id=current_user.id, limit=limit)


@app.get("/api/activities/{activity_id}", response_model=schemas.ActivityResponse)
def read_activity(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = crud.get_activity_record(db, activity_id, user_id=current_user.id)
    if activity is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    return activity


@app.put("/api/activities/{activity_id}", response_model=schemas.ActivityResponse)
def update_activity(
    activity_id: int,
    payload: ManualActivityInput,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = crud.get_activity_record(db, activity_id, user_id=current_user.id)
    if activity is None:
        raise HTTPException(status_code=404, detail="Activity not found")

    previous_date = activity.date
    activity.date = payload.date.isoformat()
    activity.activity_type = payload.activity_type
    activity.seconds_of_duration = payload.seconds_of_duration
    activity.calories_burned = payload.calories_burned
    activity.beats_per_minute_average = payload.beats_per_minute_average
    db.flush()

    if previous_date == activity.date:
        refresh_daily_summary(db, activity.date, user_id=current_user.id)
    else:
        refresh_daily_summary(
            db, previous_date, user_id=current_user.id, create_if_missing=False
        )
        refresh_daily_summary(db, activity.date, user_id=current_user.id)

    db.commit()
    db.refresh(activity)
    return activity


@app.delete("/api/activities/{activity_id}", status_code=204)
def delete_activity(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    activity = crud.get_activity_record(db, activity_id, user_id=current_user.id)
    if activity is None:
        raise HTTPException(status_code=404, detail="Activity not found")

    activity_date = activity.date
    db.delete(activity)
    db.flush()
    refresh_daily_summary(
        db, activity_date, user_id=current_user.id, create_if_missing=False
    )
    db.commit()
    return Response(status_code=204)


if __name__ == "__main__":
    import uvicorn

    print(f"\nNutriGarmin server running on: http://127.0.0.1:8001\n")

    # Run the development server when this file is executed directly.
    uvicorn.run(
        "main:app",
        host="127.0.0.1",
        port=8001,
        reload=True,
        reload_includes=["*.py", "*.html", "*.css"],
        app_dir=str(BASE_DIR),
        reload_dirs=[str(BASE_DIR)],
    )
