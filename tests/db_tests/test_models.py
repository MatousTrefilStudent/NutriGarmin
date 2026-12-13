import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from db import models
from db.models import ActivityRecord, DailySummary, FoodEntry, User


@pytest.fixture
def db_session():
    """Provides an isolated, in-memory SQLite database session for each test function."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        models.Base.metadata.drop_all(bind=engine)


@pytest.fixture
def sample_user(db_session):
    """Fixture providing a persisted sample User."""
    user = User(
        id=1,
        username="testuser",
        email="test@example.com",
        hashed_password="hashed-test-password",
        age=28,
        height_cm=178.5,
        weight_kg=74.0,
        bmr=1720.0,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def test_model_tablenames():
    """Verify ORM models have the expected table names."""
    assert User.__tablename__ == "user"
    assert FoodEntry.__tablename__ == "zaznam_stravy"
    assert ActivityRecord.__tablename__ == "garmin_aktivita"
    assert DailySummary.__tablename__ == "denni_souhrn"


def test_create_and_retrieve_user(db_session):
    """Verify creating and retrieving a User record."""
    user = User(
        username="johndoe",
        email="johndoe@example.com",
        hashed_password="hashed-password",
        age=30,
        height_cm=182.0,
        weight_kg=78.5,
        bmr=1760.0,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assert user.id is not None
    queried = db_session.query(User).filter_by(username="johndoe").first()
    assert queried is not None
    assert queried.id == user.id
    assert queried.age == 30
    assert queried.height_cm == 182.0
    assert queried.weight_kg == 78.5
    assert queried.bmr == 1760.0


def test_user_unique_username_constraint(db_session):
    """Verify that creating two users with the same username raises an IntegrityError."""
    user1 = User(
        username="unique_user",
        email="unique@example.com",
        hashed_password="hashed-password",
        age=25,
    )
    db_session.add(user1)
    db_session.commit()

    user2 = User(
        username="unique_user",
        email="unique2@example.com",
        hashed_password="hashed-password",
        age=35,
    )
    db_session.add(user2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_create_and_retrieve_food_entry(db_session, sample_user):
    """Verify creating and retrieving a FoodEntry record."""
    food = FoodEntry(
        user_id=sample_user.id,
        date="2026-10-17",
        food_name="Oatmeal with Honey",
        grams_of_food=200.0,
        calories_consumed=250.0,
        grams_of_protein=8.0,
        grams_of_carbs=45.0,
        grams_of_fat=4.0,
    )
    db_session.add(food)
    db_session.commit()
    db_session.refresh(food)

    assert food.id is not None
    queried = db_session.query(FoodEntry).filter_by(id=food.id).first()
    assert queried is not None
    assert queried.user_id == sample_user.id
    assert queried.date == "2026-10-17"
    assert queried.food_name == "Oatmeal with Honey"
    assert queried.grams_of_food == 200.0
    assert queried.calories_consumed == 250.0
    assert queried.grams_of_protein == 8.0
    assert queried.grams_of_carbs == 45.0
    assert queried.grams_of_fat == 4.0


def test_food_entry_default_values(db_session, sample_user):
    """Verify default nutrient gram values and user_id in FoodEntry."""
    food = FoodEntry(
        user_id=sample_user.id,
        date="2026-10-17",
        food_name="Water",
        grams_of_food=250.0,
        calories_consumed=0.0,
    )
    db_session.add(food)
    db_session.commit()
    db_session.refresh(food)

    assert food.user_id == sample_user.id
    assert food.grams_of_protein == 0.0
    assert food.grams_of_carbs == 0.0
    assert food.grams_of_fat == 0.0


def test_create_and_retrieve_activity_record(db_session, sample_user):
    """Verify creating and retrieving an ActivityRecord."""
    activity = ActivityRecord(
        user_id=sample_user.id,
        date="2026-10-17",
        activity_type="running",
        seconds_of_duration=3600,
        calories_burned=600.0,
        beats_per_minute_average=155,
    )
    db_session.add(activity)
    db_session.commit()
    db_session.refresh(activity)

    assert activity.id is not None
    queried = db_session.query(ActivityRecord).filter_by(id=activity.id).first()
    assert queried is not None
    assert queried.user_id == sample_user.id
    assert queried.date == "2026-10-17"
    assert queried.activity_type == "running"
    assert queried.seconds_of_duration == 3600
    assert queried.calories_burned == 600.0
    assert queried.beats_per_minute_average == 155


def test_activity_record_nullable_beats_per_minute_average_and_default_user(db_session, sample_user):
    """Verify average heart rate is nullable and user_id defaults to 1."""
    activity = ActivityRecord(
        user_id=sample_user.id,
        date="2026-10-17",
        activity_type="walking",
        seconds_of_duration=1800,
        calories_burned=120.0,
        beats_per_minute_average=None,
    )
    db_session.add(activity)
    db_session.commit()
    db_session.refresh(activity)

    assert activity.user_id == sample_user.id
    assert activity.beats_per_minute_average is None


def test_create_and_retrieve_daily_summary(db_session, sample_user):
    """Verify creating and retrieving a DailySummary."""
    summary = DailySummary(
        user_id=sample_user.id,
        date="2026-10-17",
        calories_consumed=2200.0,
        calories_burned=2400.0,
        calories_net_balance=-200.0,
    )
    db_session.add(summary)
    db_session.commit()
    db_session.refresh(summary)

    assert summary.id is not None
    queried = db_session.query(DailySummary).filter_by(date="2026-10-17").first()
    assert queried is not None
    assert queried.user_id == sample_user.id
    assert queried.calories_consumed == 2200.0
    assert queried.calories_burned == 2400.0
    assert queried.calories_net_balance == -200.0


def test_daily_summary_defaults(db_session, sample_user):
    """Verify default values in DailySummary (user_id=1 and calorie metrics default to 0.0)."""
    summary = DailySummary(user_id=sample_user.id, date="2026-10-18")
    db_session.add(summary)
    db_session.commit()
    db_session.refresh(summary)

    assert summary.user_id == sample_user.id
    assert summary.calories_consumed == 0.0
    assert summary.calories_burned == 0.0
    assert summary.calories_net_balance == 0.0


def test_daily_summary_unique_per_user_and_date(db_session, sample_user):
    summary1 = DailySummary(user_id=sample_user.id, date="2026-10-17")
    db_session.add(summary1)
    db_session.commit()

    summary2 = DailySummary(user_id=sample_user.id, date="2026-10-17")
    db_session.add(summary2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    another_user = User(
        username="another",
        email="another@example.com",
        hashed_password="hashed-password",
    )
    db_session.add(another_user)
    db_session.commit()
    db_session.add(DailySummary(user_id=another_user.id, date="2026-10-17"))
    db_session.commit()


def test_foreign_key_references():
    """Verify that foreign keys are configured to point to user.id."""
    food_fks = list(FoodEntry.__table__.c.user_id.foreign_keys)
    assert len(food_fks) == 1
    assert food_fks[0].target_fullname == "user.id"

    activity_fks = list(ActivityRecord.__table__.c.user_id.foreign_keys)
    assert len(activity_fks) == 1
    assert activity_fks[0].target_fullname == "user.id"

    summary_fks = list(DailySummary.__table__.c.user_id.foreign_keys)
    assert len(summary_fks) == 1
    assert summary_fks[0].target_fullname == "user.id"


def test_record_ownership_is_required_without_a_default():
    for model in (FoodEntry, ActivityRecord, DailySummary):
        user_id_column = model.__table__.c.user_id
        assert user_id_column.nullable is False
        assert user_id_column.default is None

    assert User.__table__.c.role.default.arg == "user"
