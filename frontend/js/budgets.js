/**
 * budgets.js - Monthly budget setting, progress indicator, and 80% / 100% alert banners.
 */

import { apiRequest, escapeHtml, formatINR, showToast } from "./api.js";

export function renderBudgetBanner(budgetStatus) {
  const banner = document.getElementById("global-budget-banner");
  if (!budgetStatus || budgetStatus.alert_level === "unset" || budgetStatus.alert_level === "ok") {
    banner.classList.add("hidden");
    banner.textContent = "";
    return;
  }

  banner.className =
    budgetStatus.alert_level === "exceeded_100" ? "alert alert-danger" : "alert alert-warning";
  banner.textContent = budgetStatus.alert_message;
  banner.classList.remove("hidden");
}

export function initBudgets({ getSelectedMonth, onBudgetUpdated }) {
  const budgetForm = document.getElementById("budget-form");
  const monthInput = document.getElementById("budget-month-input");
  const limitInput = document.getElementById("budget-limit-input");
  const statusCard = document.getElementById("budget-status-card");
  const progressBar = document.getElementById("budget-progress-bar");
  const historyTbody = document.getElementById("budget-history-tbody");

  function getStatusBadge(level) {
    if (level === "exceeded_100") return '<span class="badge badge-danger">100%+ Exceeded</span>';
    if (level === "warning_80") return '<span class="badge badge-warn">80%+ Warning</span>';
    if (level === "ok") return '<span class="badge badge-ok">On Track</span>';
    return '<span class="badge badge-debit">Not Set</span>';
  }

  function renderCurrentBudget(current) {
    if (!current) return;
    if (!monthInput.value) {
      monthInput.value = current.month;
    }

    const pct = Math.min(current.percentage || 0, 100);
    progressBar.style.width = `${pct}%`;
    progressBar.className = "progress-fill";
    if (current.alert_level === "exceeded_100") progressBar.classList.add("danger");
    else if (current.alert_level === "warning_80") progressBar.classList.add("warn");

    if (current.budget_limit) {
      statusCard.innerHTML = `
        <p><strong>Month:</strong> ${escapeHtml(current.month)} &nbsp; ${getStatusBadge(current.alert_level)}</p>
        <p class="mt-20"><strong>Spent:</strong> ${formatINR(current.spent)} / <strong>Limit:</strong> ${formatINR(current.budget_limit)} (${current.percentage}%)</p>
        <p class="muted">${escapeHtml(current.alert_message)}</p>
      `;
    } else {
      statusCard.innerHTML = `
        <p><strong>Month:</strong> ${escapeHtml(current.month)}</p>
        <p class="muted">Spent so far: ${formatINR(current.spent)}. Set a budget on the left to enable 80% and 100% alerts.</p>
      `;
    }
  }

  function renderHistory(history) {
    if (!history || !history.length) {
      historyTbody.innerHTML =
        '<tr><td colspan="7" class="text-center muted">No budgets saved yet.</td></tr>';
      return;
    }

    historyTbody.innerHTML = history
      .map((item) => {
        const remainingClass = item.remaining < 0 ? "text-danger" : "text-success";
        return `
          <tr>
            <td><strong>${escapeHtml(item.month)}</strong></td>
            <td class="text-right">${formatINR(item.budget_limit)}</td>
            <td class="text-right">${formatINR(item.spent)}</td>
            <td class="text-right ${remainingClass}">${formatINR(item.remaining)}</td>
            <td class="text-right">${item.percentage}%</td>
            <td>${getStatusBadge(item.alert_level)}</td>
            <td class="text-center">
              <button class="btn-icon-del" data-delete-budget="${escapeHtml(item.month)}" type="button">Delete</button>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  historyTbody.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-delete-budget]");
    if (!btn) return;
    const month = btn.dataset.deleteBudget;

    try {
      const res = await apiRequest(`/api/budgets/${encodeURIComponent(month)}`, {
        method: "DELETE",
      });
      showToast(res.message, "info");
      await loadBudgets();
      await onBudgetUpdated();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  async function loadBudgets() {
    const selectedMonth = getSelectedMonth();
    const qs = selectedMonth ? `?month=${encodeURIComponent(selectedMonth)}` : "";
    const data = await apiRequest(`/api/budgets${qs}`);
    if (selectedMonth) {
      monthInput.value = selectedMonth;
    } else if (data.current && data.current.month) {
      monthInput.value = data.current.month;
    }
    renderCurrentBudget(data.current);
    renderHistory(data.history);
    renderBudgetBanner(data.current);
  }

  budgetForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const month = monthInput.value.trim();
    const budget_limit = parseFloat(limitInput.value);

    try {
      const res = await apiRequest("/api/budgets", {
        method: "POST",
        body: JSON.stringify({ month, budget_limit }),
      });
      showToast(res.message, "success");
      await loadBudgets();
      await onBudgetUpdated();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  return { loadBudgets };
}
