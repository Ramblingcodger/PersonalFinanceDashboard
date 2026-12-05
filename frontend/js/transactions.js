/**
 * transactions.js - CSV upload, sample data loading, search & filtering,
 * manual category editing, and transaction deletion.
 */

import { CATEGORIES, apiRequest, escapeHtml, formatINR, showToast } from "./api.js";

export function initTransactions({ getSelectedMonth, onDataChanged }) {
  const searchInput = document.getElementById("filter-search");
  const categorySelect = document.getElementById("filter-category");
  const typeSelect = document.getElementById("filter-type");
  const sortSelect = document.getElementById("filter-sort");
  const unusualCheckbox = document.getElementById("filter-unusual");
  const tbody = document.getElementById("transactions-tbody");
  const countLabel = document.getElementById("txn-count-label");

  const uploadForm = document.getElementById("csv-upload-form");
  const fileInput = document.getElementById("csv-file-input");
  const uploadResult = document.getElementById("upload-result");
  const clearDataBtn = document.getElementById("clear-data-btn");

  const manualForm = document.getElementById("manual-txn-form");
  const manualDate = document.getElementById("manual-date");
  const manualDesc = document.getElementById("manual-desc");
  const manualType = document.getElementById("manual-type");
  const manualAmount = document.getElementById("manual-amount");
  const manualMode = document.getElementById("manual-mode");
  const manualCategory = document.getElementById("manual-category");

  // Default manual transaction date to today
  if (manualDate && !manualDate.value) {
    manualDate.value = new Date().toISOString().slice(0, 10);
  }

  manualForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/api/transactions", {
        method: "POST",
        body: JSON.stringify({
          txn_date: manualDate.value,
          description: manualDesc.value.trim(),
          txn_type: manualType.value,
          amount: parseFloat(manualAmount.value),
          payment_mode: manualMode.value,
          category: manualCategory.value,
        }),
      });
      showToast(res.message, "success");
      manualDesc.value = "";
      manualAmount.value = "";
      manualCategory.value = "Auto";
      await onDataChanged();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  function buildFilterQuery() {
    const params = new URLSearchParams();
    const search = searchInput.value.trim();
    const category = categorySelect.value;
    const txnType = typeSelect.value;
    const sortBy = sortSelect.value;
    const month = getSelectedMonth();

    if (search) params.set("search", search);
    if (category) params.set("category", category);
    if (txnType) params.set("txn_type", txnType);
    if (sortBy) params.set("sort_by", sortBy);
    if (month) params.set("month", month);
    if (unusualCheckbox.checked) params.set("unusual_only", "true");
    return params.toString();
  }

  async function loadTransactions() {
    const qs = buildFilterQuery();
    const data = await apiRequest(`/api/transactions${qs ? `?${qs}` : ""}`);
    renderTransactionsTable(data.transactions);
    countLabel.textContent = `Showing ${data.count} transaction${data.count === 1 ? "" : "s"}`;
  }

  function renderTransactionsTable(transactions) {
    if (!transactions.length) {
      tbody.innerHTML =
        '<tr><td colspan="7" class="text-center muted">No matching transactions found.</td></tr>';
      return;
    }

    tbody.innerHTML = transactions
      .map((t) => {
        const typeBadge =
          t.txn_type === "Credit"
            ? '<span class="badge badge-credit">Credit</span>'
            : '<span class="badge badge-debit">Debit</span>';

        const unusualBadge = t.is_unusual
          ? '<span class="badge badge-unusual" title="Flagged as unusually large spend">Large Spend</span>'
          : "";

        const amountClass = t.txn_type === "Credit" ? "text-success" : "text-danger";
        const amountPrefix = t.txn_type === "Credit" ? "+" : "-";

        const categoryOptions = CATEGORIES.map(
          (cat) =>
            `<option value="${cat}" ${cat === t.category ? "selected" : ""}>${cat}</option>`
        ).join("");

        return `
          <tr data-txn-id="${t.id}">
            <td>${escapeHtml(t.txn_date)}</td>
            <td>
              <div><strong>${escapeHtml(t.merchant)}</strong>${unusualBadge}</div>
              <div class="muted small-text">${escapeHtml(t.description)}</div>
            </td>
            <td>${escapeHtml(t.payment_mode)}</td>
            <td>
              <select class="cat-select" data-id="${t.id}" aria-label="Change category for ${escapeHtml(t.merchant)}">
                ${categoryOptions}
              </select>
            </td>
            <td>${typeBadge}</td>
            <td class="text-right ${amountClass}"><strong>${amountPrefix}${formatINR(t.amount)}</strong></td>
            <td class="text-center">
              <button class="btn-icon-del" data-delete-id="${t.id}" type="button">Delete</button>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  // Inline category change handler (delegated)
  tbody.addEventListener("change", async (e) => {
    const select = e.target.closest(".cat-select");
    if (!select) return;

    const txnId = select.dataset.id;
    const category = select.value;
    try {
      await apiRequest(`/api/transactions/${txnId}/category`, {
        method: "PATCH",
        body: JSON.stringify({ category }),
      });
      showToast(`Category updated to ${category}.`, "success");
      await onDataChanged();
    } catch (err) {
      showToast(err.message, "error");
      await loadTransactions();
    }
  });

  // Delete single transaction handler (delegated)
  tbody.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-delete-id]");
    if (!btn) return;
    const txnId = btn.dataset.deleteId;

    try {
      await apiRequest(`/api/transactions/${txnId}`, { method: "DELETE" });
      showToast("Transaction deleted.", "info");
      await onDataChanged();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Search & filter listeners
  let searchTimer = null;
  searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadTransactions, 200);
  });
  [categorySelect, typeSelect, sortSelect, unusualCheckbox].forEach((el) => {
    el.addEventListener("change", loadTransactions);
  });

  // CSV Upload handler
  uploadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    uploadResult.classList.add("hidden");

    const file = fileInput.files[0];
    if (!file) {
      showToast("Please choose a .csv file first.", "error");
      return;
    }

    const formData = new FormData();
    formData.append("file", file);

    try {
      const res = await apiRequest("/api/transactions/upload", {
        method: "POST",
        body: formData,
      });
      uploadResult.className = "alert alert-success";
      uploadResult.textContent = `${res.message} (Skipped invalid/blank rows: ${res.summary.skipped_rows})`;
      uploadResult.classList.remove("hidden");
      fileInput.value = "";
      showToast(res.message, "success");
      await onDataChanged();
    } catch (err) {
      uploadResult.className = "alert alert-danger";
      uploadResult.textContent = err.message;
      uploadResult.classList.remove("hidden");
      showToast(err.message, "error");
    }
  });

  async function loadSampleData() {
    try {
      const res = await apiRequest("/api/transactions/load-sample", { method: "POST" });
      showToast(res.message, "success");
      await onDataChanged();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  clearDataBtn.addEventListener("click", async () => {
    if (!window.confirm("Remove all your uploaded transactions? This cannot be undone.")) {
      return;
    }
    try {
      const res = await apiRequest("/api/transactions", { method: "DELETE" });
      showToast(res.message, "info");
      await onDataChanged();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  return { loadTransactions, loadSampleData, buildFilterQuery };
}
