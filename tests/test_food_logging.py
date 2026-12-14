from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import pytest
import requests
from fastapi import HTTPException

from adapters.food_providers import (
    FoodDatabaseAggregator,
    FoodDatabaseProvider,
    FoodProvidersUnavailable,
    OpenFoodFactsProvider,
)
from db import models
from routers.food_input import (
    delete_food_entry,
    get_food_calories_history,
    get_food_daily_summary,
    get_food_entries,
    get_food_entry,
    get_recent_food_entries,
    update_food_entry,
)
from schemas.food_input import FoodEntryUpdate, FoodItemPer100g
from services.unified_food_service import UnifiedFoodInput, log_unified_food


class FailingProvider(FoodDatabaseProvider):
    source = "Unavailable"

    def search_by_name(self, query: str) -> list[FoodItemPer100g]:
        raise requests.Timeout("provider timed out")

    def search_by_barcode(self, barcode: str) -> FoodItemPer100g | None:
        raise requests.Timeout("provider timed out")


class StaticProvider(FoodDatabaseProvider):
    source = "Test provider"

    def __init__(self, items: list[FoodItemPer100g]) -> None:
        self.items = items

    def search_by_name(self, query: str) -> list[FoodItemPer100g]:
        return self.items

    def search_by_barcode(self, barcode: str) -> FoodItemPer100g | None:
        return next((item for item in self.items if item.barcode == barcode), None)


def test_food_database_aggregator_continues_after_provider_timeout_and_deduplicates():
    first = FoodItemPer100g(
        name="Ovesné vločky",
        barcode="123456",
        source="First provider",
        calories_kcal_100g=370,
        protein_g_100g=13,
        carbs_g_100g=60,
        fat_g_100g=7,
    )
    duplicate = first.model_copy(update={"source": "Second provider"})
    distinct_without_barcode = first.model_copy(
        update={"name": "Jablko", "barcode": None, "source": "Second provider"}
    )
    aggregator = FoodDatabaseAggregator(
        [
            FailingProvider(),
            StaticProvider([first]),
            StaticProvider([duplicate, distinct_without_barcode]),
        ]
    )

    results = aggregator.search_by_name("oves")

    assert results == [first, distinct_without_barcode]
    assert aggregator.search_by_barcode("123456") == first


def test_food_database_aggregator_reports_when_all_providers_fail():
    aggregator = FoodDatabaseAggregator([FailingProvider(), FailingProvider()])

    with pytest.raises(FoodProvidersUnavailable):
        aggregator.search_by_name("yogurt")
    with pytest.raises(FoodProvidersUnavailable):
        aggregator.search_by_barcode("123456")


def test_open_food_facts_retries_once_after_transient_server_error(monkeypatch):
    import adapters.food_providers as food_providers

    first, second = requests.Response(), requests.Response()
    first.status_code = 503
    second.status_code = 200
    second._content = b'{"products": []}'
    calls = []

    def fake_get(*args, **kwargs):
        calls.append(args[0])
        return first if len(calls) == 1 else second

    monkeypatch.setattr(food_providers.requests, "get", fake_get)
    monkeypatch.setattr(food_providers.time, "sleep", lambda delay: None)

    assert OpenFoodFactsProvider().search_by_name("yogurt") == []
    assert len(calls) == 2


def test_open_food_facts_name_search_sends_query_to_text_search_endpoint(monkeypatch):
    import adapters.food_providers as food_providers

    response = requests.Response()
    response.status_code = 200
    response._content = b'{"products": []}'
    captured = {}

    def fake_get(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return response

    monkeypatch.setattr(food_providers.requests, "get", fake_get)

    assert OpenFoodFactsProvider().search_by_name("banana") == []
    assert captured["url"].endswith("/cgi/search.pl")
    assert captured["params"]["search_terms"] == "banana"
    assert captured["params"]["search_simple"] == 1
    assert captured["params"]["action"] == "process"


def test_log_unified_food_scales_portion_and_updates_daily_summary():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False)
    db = session_factory()
    try:
        summary = models.DailySummary(
            user_id=1,
            date="2026-12-12",
            calories_consumed=50,
            calories_burned=300,
            calories_net_balance=-250,
        )
        db.add(summary)
        db.commit()

        item = UnifiedFoodInput(
            date=date(2026, 12, 12),
            food_name="Jogurt",
            source="Manual",
            amount_g=150,
            calories_kcal_100g=61,
            protein_g_100g=3.5,
            carbs_g_100g=4.7,
            fat_g_100g=3.2,
        )
        entry = log_unified_food(db, item, user_id=1)

        assert entry.calories_consumed == 91.5
        assert entry.grams_of_protein == 5.3
        assert entry.grams_of_carbs == 7.1
        assert entry.grams_of_fat == 4.8
        db.refresh(summary)
        assert summary.calories_consumed == 91.5
        assert summary.calories_burned == 300
        assert summary.calories_net_balance == -208.5

        db.add(
            models.ActivityRecord(
                user_id=1,
                date="2026-12-13",
                activity_type="Běh",
                seconds_of_duration=1800,
                calories_burned=250,
            )
        )
        db.commit()
        next_day_item = item.model_copy(update={"date": date(2026, 12, 13)})
        log_unified_food(db, next_day_item, user_id=1)
        next_day_summary = (
            db.query(models.DailySummary)
            .filter_by(user_id=1, date="2026-12-13")
            .one()
        )
        assert next_day_summary.calories_burned == 250
        assert next_day_summary.calories_net_balance == -158.5
    finally:
        db.close()
        models.Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_food_daily_summary_aggregates_only_requested_users_day(
    authenticated_test_user,
):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False)
    db = session_factory()
    try:
        db.add_all(
            [
                models.FoodEntry(
                    user_id=1,
                    date="2026-12-13",
                    food_name="Ovesná kaše",
                    grams_of_food=200,
                    calories_consumed=250,
                    grams_of_protein=10,
                    grams_of_carbs=40,
                    grams_of_fat=5,
                ),
                models.FoodEntry(
                    user_id=1,
                    date="2026-12-13",
                    food_name="Jogurt",
                    grams_of_food=100,
                    calories_consumed=80,
                    grams_of_protein=5,
                    grams_of_carbs=7,
                    grams_of_fat=3,
                ),
                models.FoodEntry(
                    user_id=1,
                    date="2026-12-12",
                    food_name="Včerejší jídlo",
                    grams_of_food=100,
                    calories_consumed=500,
                    grams_of_protein=20,
                    grams_of_carbs=50,
                    grams_of_fat=20,
                ),
                models.FoodEntry(
                    user_id=2,
                    date="2026-12-13",
                    food_name="Jídlo jiného uživatele",
                    grams_of_food=100,
                    calories_consumed=900,
                    grams_of_protein=90,
                    grams_of_carbs=90,
                    grams_of_fat=90,
                ),
                models.ActivityRecord(
                    user_id=1,
                    date="2026-12-13",
                    activity_type="Běh",
                    seconds_of_duration=1800,
                    calories_burned=300,
                ),
                models.ActivityRecord(
                    user_id=1,
                    date="2026-12-12",
                    activity_type="Včerejší běh",
                    seconds_of_duration=1800,
                    calories_burned=200,
                ),
            ]
        )
        db.commit()

        summary = get_food_daily_summary(
            date(2026, 12, 13), db, current_user=authenticated_test_user
        )

        assert summary.calories_kcal == 330
        assert summary.protein_g == 15
        assert summary.carbs_g == 47
        assert summary.fat_g == 8
        assert summary.calories_burned_kcal == 300
        assert summary.net_calories_kcal == 30

        empty_summary = get_food_daily_summary(
            date(2026, 12, 14), db, current_user=authenticated_test_user
        )
        assert empty_summary.calories_kcal == 0
        assert empty_summary.protein_g == 0
        assert empty_summary.calories_burned_kcal == 0
        assert empty_summary.net_calories_kcal == 0
    finally:
        db.close()
        models.Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_food_calories_history_returns_complete_user_scoped_date_range(
    authenticated_test_user,
):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False)
    db = session_factory()
    try:
        db.add_all(
            [
                models.FoodEntry(
                    user_id=1,
                    date="2026-12-12",
                    food_name="Snídaně",
                    grams_of_food=100,
                    calories_consumed=250,
                ),
                models.FoodEntry(
                    user_id=1,
                    date="2026-12-12",
                    food_name="Oběd",
                    grams_of_food=100,
                    calories_consumed=450,
                ),
                models.ActivityRecord(
                    user_id=1,
                    date="2026-12-12",
                    activity_type="Běh",
                    seconds_of_duration=1800,
                    calories_burned=300,
                ),
                models.FoodEntry(
                    user_id=2,
                    date="2026-12-12",
                    food_name="Soukromé jídlo",
                    grams_of_food=100,
                    calories_consumed=900,
                ),
                models.ActivityRecord(
                    user_id=2,
                    date="2026-12-12",
                    activity_type="Cizí aktivita",
                    seconds_of_duration=1800,
                    calories_burned=800,
                ),
            ]
        )
        db.commit()

        history = get_food_calories_history(
            date(2026, 12, 11),
            date(2026, 12, 13),
            db,
            current_user=authenticated_test_user,
        )

        assert [day.date for day in history] == [
            date(2026, 12, 11),
            date(2026, 12, 12),
            date(2026, 12, 13),
        ]
        assert [(day.calories_kcal, day.calories_burned_kcal) for day in history] == [
            (0, 0),
            (700, 300),
            (0, 0),
        ]

        with pytest.raises(HTTPException) as error:
            get_food_calories_history(
                date(2026, 12, 1),
                date(2026, 12, 31),
                db,
                current_user=authenticated_test_user,
            )
        assert error.value.status_code == 400
    finally:
        db.close()
        models.Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_recent_food_entries_are_newest_first_and_user_scoped(authenticated_test_user):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False)
    db = session_factory()
    try:
        db.add_all(
            [
                models.FoodEntry(
                    user_id=1,
                    date="2026-12-12",
                    food_name="Starší jídlo",
                    grams_of_food=100,
                    calories_consumed=100,
                ),
                models.FoodEntry(
                    user_id=1,
                    date="2026-12-13",
                    food_name="Novější jídlo",
                    grams_of_food=150,
                    calories_consumed=200,
                ),
                models.FoodEntry(
                    user_id=2,
                    date="2026-12-14",
                    food_name="Jídlo jiného uživatele",
                    grams_of_food=200,
                    calories_consumed=300,
                ),
            ]
        )
        db.commit()

        recent = get_recent_food_entries(
            limit=5, db=db, current_user=authenticated_test_user
        )
        assert [entry.food_name for entry in recent] == [
            "Novější jídlo",
            "Starší jídlo",
        ]
        assert recent[0].amount_g == 150
        assert recent[0].calories_kcal == 200
        assert set(recent[0].model_dump()) == {
            "id",
            "date",
            "food_name",
            "amount_g",
            "calories_kcal",
        }
        assert (
            get_recent_food_entries(
                limit=1, db=db, current_user=authenticated_test_user
            )[0].food_name
            == "Novější jídlo"
        )
    finally:
        db.close()
        models.Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_food_entry_list_and_detail_are_user_scoped(authenticated_test_user):
    from main import app

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False)
    db = session_factory()
    try:
        db.add_all(
            [
                models.FoodEntry(
                    user_id=1,
                    date="2026-12-13",
                    food_name="Večeře",
                    grams_of_food=250,
                    calories_consumed=425,
                    grams_of_protein=30,
                    grams_of_carbs=45,
                    grams_of_fat=12,
                ),
                models.FoodEntry(
                    user_id=2,
                    date="2026-12-14",
                    food_name="Soukromé jídlo",
                    grams_of_food=100,
                    calories_consumed=100,
                ),
            ]
        )
        db.commit()

        foods = get_food_entries(db, current_user=authenticated_test_user)
        assert len(foods) == 1
        assert foods[0].food_name == "Večeře"
        assert foods[0].protein_g == 30
        assert (
            get_food_entry(
                foods[0].id, db, current_user=authenticated_test_user
            ).calories_kcal
            == 425
        )

        with pytest.raises(HTTPException) as error:
            get_food_entry(999, db, current_user=authenticated_test_user)
        assert error.value.status_code == 404

        assert "/foods" in app.openapi()["paths"]
        assert "/foods/{food_id}" in app.openapi()["paths"]
        assert "/api/food/entries" in app.openapi()["paths"]
        assert "/api/food/entries/{entry_id}" in app.openapi()["paths"]
    finally:
        db.close()
        models.Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_food_update_and_delete_recalculate_daily_summaries(authenticated_test_user):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False)
    db = session_factory()
    try:
        entry = models.FoodEntry(
            user_id=1,
            date="2026-12-12",
            food_name="Jogurt",
            grams_of_food=150,
            calories_consumed=100,
            grams_of_protein=8,
            grams_of_carbs=12,
            grams_of_fat=2,
        )
        db.add_all(
            [
                entry,
                models.ActivityRecord(
                    user_id=1,
                    date="2026-12-12",
                    activity_type="Běh",
                    seconds_of_duration=1800,
                    calories_burned=250,
                ),
                models.FoodEntry(
                    user_id=1,
                    date="2026-12-13",
                    food_name="Snídaně",
                    grams_of_food=200,
                    calories_consumed=300,
                    grams_of_protein=15,
                    grams_of_carbs=40,
                    grams_of_fat=5,
                ),
                models.ActivityRecord(
                    user_id=1,
                    date="2026-12-13",
                    activity_type="Chůze",
                    seconds_of_duration=1200,
                    calories_burned=100,
                ),
            ]
        )
        db.commit()
        entry_id = entry.id

        updated = update_food_entry(
            entry_id,
            FoodEntryUpdate(
                date=date(2026, 12, 13),
                food_name="Tvaroh",
                amount_g=180,
                calories_kcal=220,
                protein_g=32,
                carbs_g=8,
                fat_g=4,
            ),
            db,
            current_user=authenticated_test_user,
        )
        assert updated.food_name == "Tvaroh"
        assert updated.amount_g == 180
        assert updated.protein_g == 32

        old_summary = db.query(models.DailySummary).filter_by(
            user_id=1, date="2026-12-12"
        ).one()
        new_summary = db.query(models.DailySummary).filter_by(
            user_id=1, date="2026-12-13"
        ).one()
        assert old_summary.calories_consumed == 0
        assert old_summary.calories_burned == 250
        assert old_summary.calories_net_balance == -250
        assert new_summary.calories_consumed == 520
        assert new_summary.calories_burned == 100
        assert new_summary.calories_net_balance == 420

        response = delete_food_entry(
            entry_id, db, current_user=authenticated_test_user
        )
        assert response.status_code == 204
        db.expire_all()
        assert db.query(models.FoodEntry).filter_by(id=entry_id).one_or_none() is None
        new_summary = db.query(models.DailySummary).filter_by(
            user_id=1, date="2026-12-13"
        ).one()
        assert new_summary.calories_consumed == 300
        assert new_summary.calories_burned == 100
        assert new_summary.calories_net_balance == 200

        with pytest.raises(HTTPException) as error:
            delete_food_entry(
                entry_id, db, current_user=authenticated_test_user
            )
        assert error.value.status_code == 404
    finally:
        db.close()
        models.Base.metadata.drop_all(bind=engine)
        engine.dispose()
