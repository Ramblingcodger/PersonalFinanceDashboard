/**
 * live.js - Bank/UPI SMS alert reader, live payment webhook simulator,
 * and automatic real-time dashboard polling.
 */

import { apiRequest, formatINR, showToast } from "./api.js";

const SMS_PRESETS = {
  swiggy:
    "Rs. 540.00 debited from A/c **4521 on 05-12-2026 to VPA swiggy@okicici (UPI Ref 634019283).",
  amazon:
    "INR 2,499.00 spent on your HDFC Card xx8812 at AMAZON PAY INDIA on 05-12-2026.",
  salary:
    "Your A/c **4521 is credited with Rs 25,000.00 on 05-12-2026 from TECHCORP INDIA via NEFT.",
};

const SIMULATED_PAYMENTS = [
  "Rs. 365.00 debited from A/c **4521 via UPI to VPA zomato@ybl.",
  "INR 410.00 paid to UBER INDIA via UPI.",
  "Rs. 1,299.00 spent on Card xx8812 at FLIPKART RETAIL INDIA.",
  "Rs. 649.00 debited via UPI to NETFLIX INDIA.",
];

export function initLiveSync({ onLiveTransactionArrived }) {
  const toggleBtn = document.getElementById("live-sync-toggle");
  const toggleLabel = document.getElementById("live-sync-label");
  const smsForm = document.getElementById("sms-parse-form");
  const smsInput = document.getElementById("sms-input");
  const smsResult = document.getElementById("sms-result");
  const simulateBtn = document.getElementById("simulate-live-btn");
  const webhookCodeEl = document.getElementById("webhook-curl-sample");
  const copyWebhookBtn = document.getElementById("copy-webhook-btn");

  let isLiveEnabled = true;
  let pollTimer = null;
  let lastKnownId = null;
  let simIndex = 0;

  // Preset SMS chips
  document.querySelectorAll("[data-sms-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.smsPreset;
      if (SMS_PRESETS[key]) {
        smsInput.value = SMS_PRESETS[key];
      }
    });
  });

  // SMS Alert Parser form
  smsForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    smsResult.classList.add("hidden");

    try {
      const res = await apiRequest("/api/transactions/parse-sms", {
        method: "POST",
        body: JSON.stringify({ sms_text: smsInput.value }),
      });
      if (res.transaction && res.transaction.id) {
        lastKnownId = res.transaction.id;
      }
      smsResult.className = "alert alert-success mt-20";
      smsResult.textContent = res.message;
      smsResult.classList.remove("hidden");
      showToast(res.message, "success");
      await onLiveTransactionArrived();
    } catch (err) {
      smsResult.className = "alert alert-danger mt-20";
      smsResult.textContent = err.message;
      smsResult.classList.remove("hidden");
      showToast(err.message, "error");
    }
  });

  // Simulate instant online UPI/Card payment via webhook
  simulateBtn.addEventListener("click", async () => {
    const smsText = SIMULATED_PAYMENTS[simIndex % SIMULATED_PAYMENTS.length];
    simIndex += 1;

    try {
      const res = await apiRequest("/api/transactions/live-webhook", {
        method: "POST",
        body: JSON.stringify({ sms_text: smsText }),
      });
      if (res.transaction && res.transaction.id) {
        lastKnownId = res.transaction.id;
      }
      showToast(res.message, "success");
      await onLiveTransactionArrived();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  async function loadWebhookInfo() {
    try {
      const data = await apiRequest("/api/transactions/webhook-info");
      const origin = window.location.origin;
      const psCommand =
        `$headers = @{ "X-Webhook-Token" = "${data.webhook_token}" }\n` +
        `$body = @{ sms_text = "Rs. 499.00 debited via UPI to VPA swiggy@okicici" } | ConvertTo-Json\n` +
        `Invoke-RestMethod -Uri "${origin}/api/transactions/live-webhook" -Method POST -Headers $headers -ContentType "application/json" -Body $body`;
      webhookCodeEl.textContent = psCommand;
    } catch (_err) {
      webhookCodeEl.textContent = "Log in to view your personal webhook command.";
    }
  }

  copyWebhookBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(webhookCodeEl.textContent);
      showToast("PowerShell webhook command copied!", "success");
    } catch (_err) {
      showToast("Please select and copy the command manually.", "info");
    }
  });

  async function pollLiveStatus() {
    if (!isLiveEnabled) return;
    try {
      const status = await apiRequest("/api/transactions/live-status");
      if (lastKnownId === null) {
        lastKnownId = status.latest_id;
        return;
      }
      if (status.latest_id > lastKnownId) {
        lastKnownId = status.latest_id;
        const txn = status.latest_txn;
        if (txn) {
          const sign = txn.txn_type === "Credit" ? "+" : "-";
          showToast(
            `Live payment read: ${sign}${formatINR(txn.amount)} at ${txn.merchant} (${txn.category})`,
            "success"
          );
        }
        await onLiveTransactionArrived();
      }
    } catch (_err) {
      // Ignore transient poll errors
    }
  }

  function startPolling() {
    stopPolling();
    pollLiveStatus();
    pollTimer = setInterval(pollLiveStatus, 2500);
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  toggleBtn.addEventListener("click", () => {
    isLiveEnabled = !isLiveEnabled;
    toggleBtn.classList.toggle("active", isLiveEnabled);
    toggleLabel.textContent = isLiveEnabled ? "Live Sync: ON" : "Live Sync: OFF";
    if (isLiveEnabled) {
      startPolling();
      showToast("Live Sync enabled — watching for incoming payments.", "info");
    } else {
      stopPolling();
      showToast("Live Sync paused.", "info");
    }
  });

  function syncBaselineId(latestId) {
    lastKnownId = latestId;
  }

  return { startPolling, stopPolling, loadWebhookInfo, syncBaselineId };
}
