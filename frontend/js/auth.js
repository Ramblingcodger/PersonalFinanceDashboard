/**
 * auth.js - Handles user registration, login, logout, and active session restoration.
 */

import { apiRequest, showToast } from "./api.js";

export function initAuth({ onAuthenticated, onLoggedOut }) {
  const tabLogin = document.getElementById("tab-login");
  const tabRegister = document.getElementById("tab-register");
  const loginForm = document.getElementById("login-form");
  const registerForm = document.getElementById("register-form");
  const authError = document.getElementById("auth-error");
  const logoutBtn = document.getElementById("logout-btn");

  function showAuthError(msg) {
    if (!msg) {
      authError.classList.add("hidden");
      authError.textContent = "";
      return;
    }
    authError.textContent = msg;
    authError.classList.remove("hidden");
  }

  function switchTab(mode) {
    showAuthError("");
    if (mode === "login") {
      tabLogin.classList.add("active");
      tabRegister.classList.remove("active");
      loginForm.classList.remove("hidden");
      registerForm.classList.add("hidden");
    } else {
      tabRegister.classList.add("active");
      tabLogin.classList.remove("active");
      registerForm.classList.remove("hidden");
      loginForm.classList.add("hidden");
    }
  }

  tabLogin.addEventListener("click", () => switchTab("login"));
  tabRegister.addEventListener("click", () => switchTab("register"));

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    showAuthError("");
    const email = document.getElementById("login-email").value.trim();
    const password = document.getElementById("login-password").value;

    try {
      const data = await apiRequest("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      showToast(`Welcome back, ${data.user.full_name}!`, "success");
      onAuthenticated(data.user);
    } catch (err) {
      showAuthError(err.message);
    }
  });

  registerForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    showAuthError("");
    const full_name = document.getElementById("reg-name").value.trim();
    const email = document.getElementById("reg-email").value.trim();
    const password = document.getElementById("reg-password").value;

    try {
      const data = await apiRequest("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({ full_name, email, password }),
      });
      showToast("Account created! Welcome to RupeeWise.", "success");
      onAuthenticated(data.user);
    } catch (err) {
      showAuthError(err.message);
    }
  });

  logoutBtn.addEventListener("click", async () => {
    try {
      await apiRequest("/api/auth/logout", { method: "POST" });
    } catch (_err) {
      // Ignore error and reset UI cleanly
    }
    showToast("You have logged out.", "info");
    onLoggedOut();
  });

  async function restoreSession() {
    try {
      const data = await apiRequest("/api/auth/me");
      onAuthenticated(data.user);
    } catch (_err) {
      onLoggedOut();
    }
  }

  return { restoreSession };
}
