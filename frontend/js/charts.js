/**
 * charts.js - Chart.js visualizations for Spending by Category, Monthly Trends, and Top 10 Merchants.
 */

import { formatINR } from "./api.js";

let categoryChart = null;
let trendsChart = null;
let merchantsChart = null;

const CATEGORY_COLORS = [
  "#2563eb", // Food
  "#0ea5e9", // Travel
  "#8b5cf6", // Shopping
  "#f59e0b", // Bills
  "#10b981", // Education
  "#ec4899", // Entertainment
  "#64748b", // Other
];

export function renderCategoryChart(spendingByCategory) {
  const ctx = document.getElementById("category-chart");
  if (categoryChart) categoryChart.destroy();

  const labels = spendingByCategory.map((item) => item.category);
  const values = spendingByCategory.map((item) => item.amount);

  categoryChart = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels,
      datasets: [
        {
          data: values,
          backgroundColor: CATEGORY_COLORS,
          borderWidth: 2,
          borderColor: "#ffffff",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: "right" },
        tooltip: {
          callbacks: {
            label: (context) => `${context.label}: ${formatINR(context.parsed)}`,
          },
        },
      },
    },
  });
}

export function renderTrendsChart(monthlyTrends) {
  const ctx = document.getElementById("trends-chart");
  if (trendsChart) trendsChart.destroy();

  const labels = monthlyTrends.map((m) => m.month);
  const incomeData = monthlyTrends.map((m) => m.income);
  const expenseData = monthlyTrends.map((m) => m.expenses);
  const savingsData = monthlyTrends.map((m) => m.savings);

  trendsChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Income",
          data: incomeData,
          backgroundColor: "rgba(22, 163, 74, 0.82)",
          borderRadius: 6,
        },
        {
          label: "Expenses",
          data: expenseData,
          backgroundColor: "rgba(220, 38, 38, 0.82)",
          borderRadius: 6,
        },
        {
          label: "Savings",
          data: savingsData,
          type: "line",
          borderColor: "#2563eb",
          backgroundColor: "#2563eb",
          tension: 0.25,
          borderWidth: 2.5,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        y: {
          beginAtZero: true,
          ticks: {
            callback: (val) => `₹${Number(val).toLocaleString("en-IN")}`,
          },
        },
      },
      plugins: {
        tooltip: {
          callbacks: {
            label: (context) => `${context.dataset.label}: ${formatINR(context.parsed.y)}`,
          },
        },
      },
    },
  });
}

export function renderMerchantsChart(topMerchants) {
  const ctx = document.getElementById("merchants-chart");
  if (merchantsChart) merchantsChart.destroy();

  const labels = topMerchants.map((m) => `${m.merchant} (${m.txn_count})`);
  const values = topMerchants.map((m) => m.total_spent);

  merchantsChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Total Spent",
          data: values,
          backgroundColor: "rgba(37, 99, 235, 0.85)",
          borderRadius: 6,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: {
          beginAtZero: true,
          ticks: {
            callback: (val) => `₹${Number(val).toLocaleString("en-IN")}`,
          },
        },
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (context) => `Spent: ${formatINR(context.parsed.x)}`,
          },
        },
      },
    },
  });
}
