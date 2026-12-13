(() => {
  "use strict";

  const notification = document.querySelector("#notification");
  const portionDialog = document.querySelector("#portion-dialog");
  const portionForm = document.querySelector("#portion-form");
  const results = document.querySelector("#search-results");
  const barcodeResult = document.querySelector("#barcode-result");
  let selectedFood = null;

  const today = new Date();
  const localToday = [
    today.getFullYear(),
    String(today.getMonth() + 1).padStart(2, "0"),
    String(today.getDate()).padStart(2, "0"),
  ].join("-");
  document.querySelector('input[name="date"]').value = localToday;
  document.querySelector("#portion-date").value = localToday;

  document.querySelectorAll(".tab-button").forEach((button) => {
    button.addEventListener("click", () => {
      document.querySelectorAll(".tab-button").forEach((tab) => {
        const active = tab === button;
        tab.setAttribute("aria-selected", String(active));
        tab.className = active
          ? "tab-button rounded-lg bg-emerald-700 px-4 py-3 font-semibold text-white"
          : "tab-button rounded-lg bg-slate-100 px-4 py-3 font-semibold text-slate-700";
      });
      document.querySelectorAll(".tab-panel").forEach((panel) => {
        panel.classList.toggle("hidden", panel.id !== `panel-${button.dataset.tab}`);
      });
    });
  });

  function showNotification(message, isError = false) {
    notification.textContent = message;
    notification.className = `mb-5 rounded-lg p-4 text-sm ${
      isError ? "bg-red-50 text-red-800" : "bg-emerald-50 text-emerald-800"
    }`;
  }

  async function requestJson(url, options = {}) {
    let response;
    try {
      response = await window.authFetch(url, {
        ...options,
        headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      });
    } catch {
      throw new Error("Nepodařilo se spojit se serverem. Zkuste to prosím znovu.");
    }
    const payload = await response.json();
    if (!response.ok) {
      const detail = Array.isArray(payload.detail)
        ? payload.detail.map((issue) => issue.msg).join(" ")
        : payload.detail;
      throw new Error(
        detail
          ? `Požadavek se nepodařilo dokončit: ${detail}`
          : "Požadavek se nepodařilo dokončit.",
      );
    }
    return payload;
  }

  function formatAmount(value, digits = 1) {
    return Number(value || 0).toLocaleString("cs-CZ", {
      maximumFractionDigits: digits,
    });
  }

  function portionMacros(food, amount) {
    const ratio = Number(amount) / 100;
    return {
      calories_kcal: food.calories_kcal_100g * ratio,
      protein_g: food.protein_g_100g * ratio,
      carbs_g: food.carbs_g_100g * ratio,
      fat_g: food.fat_g_100g * ratio,
    };
  }

  function macroText(macros) {
    return `${formatAmount(macros.calories_kcal)} kcal · B ${formatAmount(macros.protein_g)} g · S ${formatAmount(macros.carbs_g)} g · T ${formatAmount(macros.fat_g)} g`;
  }

  function openPortion(food) {
    selectedFood = food;
    document.querySelector("#portion-name").textContent = food.name;
    document.querySelector("#portion-source").textContent = food.source;
    document.querySelector("#portion-brand").textContent = food.brand || "";
    updatePortionPreview();
    portionDialog.showModal();
  }

  function updatePortionPreview() {
    if (!selectedFood) return;
    const amount = document.querySelector("#portion-amount").value || 0;
    document.querySelector("#portion-preview").textContent =
      `Porce ${formatAmount(amount)} g: ${macroText(portionMacros(selectedFood, amount))}`;
  }

  function renderFoodCard(food) {
    const button = document.createElement("button");
    button.type = "button";
    button.className =
      "w-full rounded-xl border border-slate-200 p-4 text-left transition hover:border-emerald-500 hover:bg-emerald-50";

    const heading = document.createElement("span");
    heading.className = "block font-semibold text-slate-900";
    heading.textContent = food.name;
    const metadata = document.createElement("span");
    metadata.className = "mt-1 block text-sm text-slate-500";
    metadata.textContent = [food.brand, food.barcode].filter(Boolean).join(" · ");
    const source = document.createElement("span");
    source.className =
      "mt-2 inline-flex rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-semibold text-emerald-800";
    source.textContent = food.source;
    const macros = document.createElement("span");
    macros.className = "mt-2 block text-sm text-slate-700";
    macros.textContent = `Na 100 g: ${macroText({
      calories_kcal: food.calories_kcal_100g,
      protein_g: food.protein_g_100g,
      carbs_g: food.carbs_g_100g,
      fat_g: food.fat_g_100g,
    })}`;
    button.append(heading, metadata, source, macros);
    button.addEventListener("click", () => openPortion(food));
    return button;
  }

  document.querySelector("#name-search-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    results.replaceChildren();
    const query = document.querySelector("#name-query").value.trim();
    try {
      const foods = await requestJson(`/api/food/search?q=${encodeURIComponent(query)}`);
      if (!foods.length) {
        results.textContent = "Pro zadaný název se nepodařilo najít žádnou potravinu.";
        return;
      }
      foods.forEach((food) => results.append(renderFoodCard(food)));
    } catch (error) {
      showNotification(error.message, true);
    }
  });

  document.querySelector("#barcode-search-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    barcodeResult.replaceChildren();
    const barcode = document.querySelector("#barcode").value.trim();
    if (!barcode) {
      showNotification("Zadejte čárový kód potraviny.", true);
      return;
    }
    try {
      const food = await requestJson(`/api/food/barcode/${encodeURIComponent(barcode)}`);
      barcodeResult.append(renderFoodCard(food));
      showNotification("Potravina byla nalezena. Vyberte množství porce.");
    } catch (error) {
      showNotification(`${error.message} Můžete pokračovat ručním zadáním.`, true);
    }
  });

  // TODO: Future camera scanner integration (e.g., html5-qrcode)
  document.querySelector("#camera-placeholder").addEventListener("click", () => {
    showNotification("Skenování fotoaparátem bude doplněno v budoucí verzi.");
  });

  document.querySelector("#portion-amount").addEventListener("input", updatePortionPreview);
  document.querySelector("#close-portion").addEventListener("click", () => portionDialog.close());

  portionForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!selectedFood) return;
    const payload = {
      ...selectedFood,
      date: document.querySelector("#portion-date").value,
      amount_g: Number(document.querySelector("#portion-amount").value),
    };
    try {
      const saved = await requestJson("/api/food/from-db", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      portionDialog.close();
      showNotification(`Uloženo: ${saved.food_name}, ${formatAmount(saved.amount_g)} g (${formatAmount(saved.calories_kcal)} kcal).`);
    } catch (error) {
      showNotification(error.message, true);
    }
  });

  const manualForm = document.querySelector("#manual-form");
  function updateManualPreview() {
    const formData = new FormData(manualForm);
    const amount = Number(formData.get("amount_g")) || 0;
    const food = {
      calories_kcal_100g: Number(formData.get("calories_kcal_100g")) || 0,
      protein_g_100g: Number(formData.get("protein_g_100g")) || 0,
      carbs_g_100g: Number(formData.get("carbs_g_100g")) || 0,
      fat_g_100g: Number(formData.get("fat_g_100g")) || 0,
    };
    document.querySelector("#manual-preview").textContent = amount > 0
      ? `Porce ${formatAmount(amount)} g: ${macroText(portionMacros(food, amount))}`
      : "Zadejte množství a výživové hodnoty.";
  }

  manualForm.addEventListener("input", updateManualPreview);
  manualForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const formData = new FormData(manualForm);
    const payload = Object.fromEntries(formData.entries());
    payload.amount_g = Number(payload.amount_g);
    payload.calories_kcal_100g = Number(payload.calories_kcal_100g);
    payload.protein_g_100g = Number(payload.protein_g_100g);
    payload.carbs_g_100g = Number(payload.carbs_g_100g);
    payload.fat_g_100g = Number(payload.fat_g_100g);
    try {
      const saved = await requestJson("/api/food/manual", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      showNotification(`Uloženo: ${saved.food_name}, ${formatAmount(saved.amount_g)} g (${formatAmount(saved.calories_kcal)} kcal).`);
      manualForm.reset();
      manualForm.elements.date.value = localToday;
      manualForm.elements.protein_g_100g.value = "0";
      manualForm.elements.carbs_g_100g.value = "0";
      manualForm.elements.fat_g_100g.value = "0";
      updateManualPreview();
    } catch (error) {
      showNotification(error.message, true);
    }
  });
})();
