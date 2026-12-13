from sqlalchemy import (
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from db.database import Base

class User(Base):
    __tablename__ = "user"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(String, nullable=False, default="user")
    coach_id = Column(Integer, ForeignKey("user.id"), nullable=True)
    age = Column(Integer)
    height_cm = Column(Float)
    weight_kg = Column(Float)
    bmr = Column(Float)
    garmin_email = Column(String, nullable=True)
    encrypted_garmin_password = Column(String, nullable=True)

    coach = relationship("User", remote_side=[id], backref="clients")

class FoodEntry(Base):
    __tablename__ = "zaznam_stravy"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("user.id"), nullable=False)
    date = Column(String, index=True)  # YYYY-MM-DD
    food_name = Column(String)
    grams_of_food = Column("amount_g", Float)
    calories_consumed = Column("calories_kcal", Float)
    grams_of_protein = Column("protein_g", Float, default=0.0)
    grams_of_carbs = Column("carbs_g", Float, default=0.0)
    grams_of_fat = Column("fat_g", Float, default=0.0)

class ActivityRecord(Base):
    __tablename__ = "garmin_aktivita"
    __table_args__ = (
        Index(
            "uq_user_garmin_activity_id",
            "user_id",
            "garmin_activity_id",
            unique=True,
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("user.id"), nullable=False)
    garmin_activity_id = Column(Integer, nullable=True)
    date = Column(String, index=True)
    activity_type = Column(String)
    seconds_of_duration = Column("duration_seconds", Integer)
    calories_burned = Column("burned_calories", Float)
    beats_per_minute_average = Column("avg_hr", Integer, nullable=True)

class DailySummary(Base):
    __tablename__ = "denni_souhrn"
    __table_args__ = (
        UniqueConstraint("user_id", "date", name="uq_user_date_summary"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("user.id"), nullable=False)
    date = Column(String, index=True)
    calories_consumed = Column("total_intake_kcal", Float, default=0.0)
    calories_burned = Column("total_burned_kcal", Float, default=0.0)
    calories_net_balance = Column("net_balance_kcal", Float, default=0.0)