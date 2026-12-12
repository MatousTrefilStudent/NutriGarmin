import logging
import os
import time
from abc import ABC, abstractmethod
from typing import Any
from urllib.parse import quote

import requests

from schemas.food_input import FoodItemPer100g

LOGGER = logging.getLogger(__name__)
REQUEST_TIMEOUT_SECONDS = 8
TRANSIENT_STATUS_CODES = {502, 503, 504}
TRANSIENT_RETRY_DELAY_SECONDS = 0.3


class FoodProvidersUnavailable(RuntimeError):
    """Raised when every configured food database request fails."""


class FoodDatabaseProvider(ABC):
    """Adapter interface for food databases."""

    source: str

    @abstractmethod
    def search_by_name(self, query: str) -> list[FoodItemPer100g]:
        """Find foods by name."""

    @abstractmethod
    def search_by_barcode(self, barcode: str) -> FoodItemPer100g | None:
        """Find a food by its EAN/UPC barcode."""


class OpenFoodFactsProvider(FoodDatabaseProvider):
    source = "Open Food Facts"
    base_url = "https://world.openfoodfacts.org/api/v2"
    search_url = "https://world.openfoodfacts.org/cgi/search.pl"
    user_agent = "NutriGarmin/1.0 (food logging feature)"

    def search_by_name(self, query: str) -> list[FoodItemPer100g]:
        response = _get(
            self.search_url,
            params={
                "search_terms": query,
                "search_simple": 1,
                "action": "process",
                "json": 1,
                "fields": "product_name,brands,code,nutriments",
                "page_size": 20,
            },
            headers={"User-Agent": self.user_agent},
        )
        products = response.json().get("products", [])
        return [
            item
            for product in products
            if (item := self._to_food_item(product)) is not None
        ]

    def search_by_barcode(self, barcode: str) -> FoodItemPer100g | None:
        response = _get(
            f"{self.base_url}/product/{quote(barcode, safe='')}.json",
            params={"fields": "product_name,brands,code,nutriments"},
            headers={"User-Agent": self.user_agent},
        )
        payload = response.json()
        if payload.get("status") != 1:
            return None
        return self._to_food_item(payload.get("product", {}))

    def _to_food_item(self, product: dict[str, Any]) -> FoodItemPer100g | None:
        nutrients = product.get("nutriments") or {}
        name = product.get("product_name")
        if not name or not _has_required_nutrients(nutrients):
            return None
        return FoodItemPer100g(
            name=name,
            brand=product.get("brands") or None,
            barcode=product.get("code") or None,
            source=self.source,
            calories_kcal_100g=_number(nutrients.get("energy-kcal_100g")),
            protein_g_100g=_number(nutrients.get("proteins_100g")),
            carbs_g_100g=_number(nutrients.get("carbohydrates_100g")),
            fat_g_100g=_number(nutrients.get("fat_100g")),
        )


class USDAFoodDataProvider(FoodDatabaseProvider):
    source = "USDA"
    base_url = "https://api.nal.usda.gov/fdc/v1"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or os.getenv("USDA_API_KEY", "DEMO_KEY")

    def search_by_name(self, query: str) -> list[FoodItemPer100g]:
        response = _get(
            f"{self.base_url}/foods/search",
            params={"query": query, "api_key": self.api_key, "pageSize": 20},
        )
        foods = response.json().get("foods", [])
        return [
            item
            for food in foods
            if (item := self._to_food_item(food)) is not None
        ]

    def search_by_barcode(self, barcode: str) -> FoodItemPer100g | None:
        response = _get(
            f"{self.base_url}/foods/search",
            params={
                "query": barcode,
                "api_key": self.api_key,
                "pageSize": 20,
            },
        )
        foods = response.json().get("foods", [])
        for food in foods:
            if str(food.get("gtinUpc") or "").strip() == barcode:
                item = self._to_food_item(food)
                if item is not None:
                    return item.model_copy(update={"barcode": barcode})
        return None

    def _to_food_item(self, food: dict[str, Any]) -> FoodItemPer100g | None:
        nutrients = food.get("foodNutrients") or []
        values: dict[str, float] = {}
        for nutrient in nutrients:
            name = str(nutrient.get("nutrientName") or "").casefold()
            unit = str(nutrient.get("unitName") or "").casefold()
            amount = nutrient.get("value")
            if amount is None:
                amount = nutrient.get("amount")
            if amount is None:
                continue
            if "energy" in name and unit == "kcal":
                values["calories"] = _number(amount)
            elif name == "protein":
                values["protein"] = _number(amount)
            elif "carbohydrate" in name:
                values["carbs"] = _number(amount)
            elif "total lipid" in name or name == "fat":
                values["fat"] = _number(amount)

        name = food.get("description")
        if not name or not all(
            key in values for key in ("calories", "protein", "carbs", "fat")
        ):
            return None
        return FoodItemPer100g(
            name=name,
            brand=food.get("brandOwner") or food.get("brandName") or None,
            barcode=str(food.get("gtinUpc") or "") or None,
            source=self.source,
            calories_kcal_100g=values["calories"],
            protein_g_100g=values["protein"],
            carbs_g_100g=values["carbs"],
            fat_g_100g=values["fat"],
        )


class FoodDatabaseAggregator:
    """Search providers independently and merge their normalized results."""

    def __init__(self, providers: list[FoodDatabaseProvider] | None = None) -> None:
        self.providers = providers if providers is not None else [
            OpenFoodFactsProvider(),
            USDAFoodDataProvider(),
        ]

    def search_by_name(self, query: str) -> list[FoodItemPer100g]:
        results: list[FoodItemPer100g] = []
        successful_providers = 0
        for provider in self.providers:
            try:
                provider_results = provider.search_by_name(query)
            except (requests.RequestException, ValueError) as exc:
                _log_provider_failure(provider, "name", exc)
            else:
                successful_providers += 1
                results.extend(provider_results)
        if not successful_providers:
            raise FoodProvidersUnavailable("All food database providers failed.")
        return self._deduplicate_by_barcode(results)

    def search_by_barcode(self, barcode: str) -> FoodItemPer100g | None:
        successful_providers = 0
        for provider in self.providers:
            try:
                item = provider.search_by_barcode(barcode)
            except (requests.RequestException, ValueError) as exc:
                _log_provider_failure(provider, "barcode", exc)
            else:
                successful_providers += 1
                if item is not None:
                    return item
        if not successful_providers:
            raise FoodProvidersUnavailable("All food database providers failed.")
        return None

    @staticmethod
    def _deduplicate_by_barcode(
        items: list[FoodItemPer100g],
    ) -> list[FoodItemPer100g]:
        results: list[FoodItemPer100g] = []
        seen_barcodes: set[str] = set()
        for item in items:
            barcode = item.barcode.strip() if item.barcode else ""
            if barcode and barcode in seen_barcodes:
                continue
            if barcode:
                seen_barcodes.add(barcode)
            results.append(item)
        return results


def _number(value: Any) -> float:
    try:
        return max(float(value or 0), 0.0)
    except (TypeError, ValueError):
        return 0.0


def _has_required_nutrients(nutrients: dict[str, Any]) -> bool:
    return all(
        nutrients.get(key) is not None
        for key in (
            "energy-kcal_100g",
            "proteins_100g",
            "carbohydrates_100g",
            "fat_100g",
        )
    )


def _get(
    url: str,
    *,
    params: dict[str, str | int],
    headers: dict[str, str] | None = None,
) -> requests.Response:
    response = requests.get(
        url,
        params=params,
        headers=headers,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    if response.status_code in TRANSIENT_STATUS_CODES:
        time.sleep(TRANSIENT_RETRY_DELAY_SECONDS)
        response = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    response.raise_for_status()
    return response


def _log_provider_failure(
    provider: FoodDatabaseProvider,
    operation: str,
    error: requests.RequestException | ValueError,
) -> None:
    status_code = getattr(getattr(error, "response", None), "status_code", None)
    if (
        isinstance(provider, USDAFoodDataProvider)
        and provider.api_key == "DEMO_KEY"
        and status_code == 429
    ):
        reason = "HTTP 429; configure USDA_API_KEY to avoid DEMO_KEY rate limits"
    elif status_code is not None:
        reason = f"HTTP {status_code}"
    else:
        reason = type(error).__name__
    LOGGER.warning("%s %s search failed (%s)", provider.source, operation, reason)
