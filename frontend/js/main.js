/**
 * main.js - Application entry point coordinating navigation, dashboard KPIs,
 * charts, transactions, monthly budgets, and CSV/PDF report exports.
 */

import { apiRequest, escapeHtml, formatINR, showToast } from "./api.js";
import { initAuth } from "./auth.js";
import { initBudgets, renderBudgetBanner } from "./budgets.js";
import { renderCategoryChart, renderMerchantsChart, renderTrendsChart } from "./charts.js";
import { initLiveSync } from "./live.js";
import { initTransactions } from "./transactions.js";

const PAGE_TITLES = {
  overview: ["Dashboard Overview", "Track income, expenses, savings, and UPI spending patterns in ₹"],
  transactions: ["Transactions", "Add, search, filter, and manually recategorise your bank & UPI entries"],
  upload: ["Upload CSV Statements", "Import bank or UPI CSV files with automatic cleaning & categorisation"],
  budgets: ["Monthly Budget & Alerts", "Set your monthly spending cap with automatic 80% and 100% alerts"],
  live: ["Live Sync & SMS Reader", "Read bank/UPI SMS alerts and watch incoming online payments update live"],
  reports: ["Export Reports", "Download formatted PDF summaries or spreadsheet-ready CSV files"],
};

const authView = document.getElementById("auth-view");
const appShell = document.getElementById("app-shell");
const globalMonthSelect = document.getElementById("global-month-filter");

const sidebar = document.getElementById("sidebar");
const sidebarBackdrop = document.getElementById("sidebar-backdrop");
const mobileMenuBtn = document.getElementById("mobile-menu-btn");

function getSelectedMonth() {
  return globalMonthSelect.value;
}

function showSection(sectionKey) {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.section === sectionKey);
  });

  document.querySelectorAll(".page-section").forEach((sec) => {
    sec.classList.toggle("hidden", sec.id !== `section-${sectionKey}`);
  });

  const [title, subtitle] = PAGE_TITLES[sectionKey] || PAGE_TITLES.overview;
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = subtitle;

  // Close mobile drawer after navigating
  sidebar.classList.remove("open");
  sidebarBackdrop.classList.add("hidden");
}

function updateMonthDropdown(availableMonths) {
  const currentVal = globalMonthSelect.value;
  const options = ['<option value="">All Months</option>'].concat(
    availableMonths.map((m) => `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`)
  );
  globalMonthSelect.innerHTML = options.join("");
  if (currentVal && availableMonths.includes(currentVal)) {
    globalMonthSelect.value = currentVal;
  }
}

function renderDashboard(data) {
  const emptyCard = document.getElementById("empty-state-card");
  emptyCard.classList.toggle("hidden", data.transaction_count > 0 || data.monthly_trends.length > 0);

  document.getElementById("kpi-income").textContent = formatINR(data.total_income);
  document.getElementById("kpi-expenses").textContent = formatINR(data.total_expenses);

  const savingsEl = document.getElementById("kpi-savings");
  savingsEl.textContent = formatINR(data.savings);
  savingsEl.className = `kpi-value ${data.savings >= 0 ? "text-success" : "text-danger"}`;
  document.getElementById("kpi-savings-rate").textContent = `${data.savings_rate}% savings rate`;

  document.getElementById("kpi-unusual").textContent = String(data.unusual_transactions.length);
  document.getElementById("kpi-unusual-hint").textContent = data.unusual_threshold
    ? `Threshold: ${formatINR(data.unusual_threshold)}+`
    : "Need 4+ debits to detect outliers";

  document.getElementById("unusual-threshold-text").textContent = data.unusual_threshold
    ? `Expenses above ${formatINR(data.unusual_threshold)} are highlighted automatically`
    : "Detected automatically using spending outliers";

  const unusualList = document.getElementById("unusual-list");
  if (!data.unusual_transactions.length) {
    unusualList.innerHTML = '<p class="muted">No unusually large transactions detected in this view.</p>';
  } else {
    unusualList.innerHTML = data.unusual_transactions
      .map(
        (item) => `
        <div class="unusual-item">
          <div>
            <div class="unusual-item-title">${escapeHtml(item.merchant)}</div>
            <div class="unusual-item-meta">${escapeHtml(item.txn_date)} · ${escapeHtml(item.category)} · ${escapeHtml(item.payment_mode)}</div>
          </div>
          <div class="unusual-item-amount">${formatINR(item.amount)}</div>
        </div>
      `
      )
      .join("");
  }

  updateMonthDropdown(data.available_months || []);
  renderBudgetBanner(data.budget_status);

  renderCategoryChart(data.spending_by_category || []);
  renderTrendsChart(data.monthly_trends || []);
  renderMerchantsChart(data.top_merchants || []);
}

let transactionsModule = null;
let budgetsModule = null;
let liveModule = null;

async function refreshAllData() {
  const month = getSelectedMonth();
  const qs = month ? `?month=${encodeURIComponent(month)}` : "";
  const dashData = await apiRequest(`/api/dashboard/summary${qs}`);
  renderDashboard(dashData);

  await Promise.all([
    transactionsModule.loadTransactions(),
    budgetsModule.loadBudgets(),
  ]);
}

liveModule = initLiveSync({
  onLiveTransactionArrived: refreshAllData,
});

transactionsModule = initTransactions({
  getSelectedMonth,
  onDataChanged: async () => {
    await refreshAllData();
    try {
      const status = await apiRequest("/api/transactions/live-status");
      liveModule.syncBaselineId(status.latest_id);
    } catch (_err) {
      // Ignore baseline sync errors
    }
  },
});

budgetsModule = initBudgets({
  getSelectedMonth,
  onBudgetUpdated: async () => {
    const month = getSelectedMonth();
    const qs = month ? `?month=${encodeURIComponent(month)}` : "";
    const dashData = await apiRequest(`/api/dashboard/summary${qs}`);
    renderBudgetBanner(dashData.budget_status);
  },
});

const auth = initAuth({
  onAuthenticated: async (user) => {
    authView.classList.add("hidden");
    appShell.classList.remove("hidden");

    document.getElementById("user-display-name").textContent = user.full_name;
    document.getElementById("user-display-email").textContent = user.email;
    document.getElementById("user-avatar").textContent = (user.full_name || "U")[0].toUpperCase();

    showSection("overview");
    try {
      await refreshAllData();
      await liveModule.loadWebhookInfo();
      liveModule.startPolling();
    } catch (err) {
      showToast(err.message, "error");
    }
  },
  onLoggedOut: () => {
    liveModule.stopPolling();
    appShell.classList.add("hidden");
    authView.classList.remove("hidden");
    globalMonthSelect.value = "";
  },
});

// Sidebar navigation & mobile drawer
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => showSection(btn.dataset.section));
});

mobileMenuBtn.addEventListener("click", () => {
  sidebar.classList.toggle("open");
  sidebarBackdrop.classList.toggle("hidden");
});
sidebarBackdrop.addEventListener("click", () => {
  sidebar.classList.remove("open");
  sidebarBackdrop.classList.add("hidden");
});

// Month filter change refreshes all charts, table, and budget banner
globalMonthSelect.addEventListener("change", refreshAllData);

// Quick sample data & onboarding buttons
document.getElementById("quick-sample-btn").addEventListener("click", transactionsModule.loadSampleData);
document.getElementById("empty-load-sample-btn").addEventListener("click", transactionsModule.loadSampleData);
document.getElementById("upload-load-sample-btn").addEventListener("click", transactionsModule.loadSampleData);
document.getElementById("empty-go-upload-btn").addEventListener("click", () => showSection("upload"));

// Export handlers (respect current search/month/category filters)
document.getElementById("export-csv-btn").addEventListener("click", () => {
  const qs = transactionsModule.buildFilterQuery();
  window.location.href = `/api/export/csv${qs ? `?${qs}` : ""}`;
});

document.getElementById("export-pdf-btn").addEventListener("click", () => {
  const qs = transactionsModule.buildFilterQuery();
  window.location.href = `/api/export/pdf${qs ? `?${qs}` : ""}`;
});

// Restore session on page load
auth.restoreSession();
