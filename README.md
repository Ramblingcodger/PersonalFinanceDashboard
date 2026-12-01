# RupeeWise — Personal Finance Dashboard

A beginner-friendly Personal Finance Dashboard built with **HTML, CSS, JavaScript, Chart.js, Python Flask, Pandas, and SQLite**. Designed for tracking bank & UPI statements in **INR (₹)** with automatic data cleaning, categorisation, monthly budget alerts, outlier detection, and PDF/CSV reporting.

---

## Project Structure & Purpose of Each File

| File / Folder | Purpose |
| :--- | :--- |
| `requirements.txt` | Lists Python dependencies (`Flask`, `pandas`, `fpdf2`, `pytest`). |
| `sample_data/sample_upi_bank_statement.csv` | Realistic multi-month Indian bank & UPI statement CSV for immediate testing. |
| `backend/app.py` | Flask application factory, automatic DB initialization, blueprint registration, and static frontend serving. |
| `backend/config.py` | Central settings: file paths, secret key, upload limits, categories, and budget alert thresholds (80% / 100%). |
| `backend/database.py` | SQLite connection helper and automatic table creation (`users`, `transactions`, `budgets`). |
| `backend/auth.py` | Password hashing (`werkzeug.security`), email validation, session helpers, and `@login_required` decorator. |
| `backend/csv_processor.py` | Pandas CSV validation, currency/date cleaning, merchant extraction, keyword-based auto-categorisation, and IQR-based unusual spend detection. |
| `backend/routes/auth_routes.py` | `/api/auth/*` endpoints for register, login, logout, and current user lookup. |
| `backend/routes/transaction_routes.py` | `/api/transactions/*` endpoints for CSV upload, sample data loading, search/filtering, manual category editing, and deletion. |
| `backend/routes/dashboard_routes.py` | `/api/dashboard/summary` endpoint calculating Total Income, Total Expenses, Savings, Category Breakdown, Monthly Trends, Top 10 Merchants, and Unusual Transactions. |
| `backend/routes/budget_routes.py` | `/api/budgets` endpoints for setting monthly limits and computing 80% warning / 100% exceeded alerts. |
| `backend/routes/export_routes.py` | `/api/export/csv` and `/api/export/pdf` endpoints for downloading formatted financial reports. |
| `backend/tests/test_app.py` | Automated pytest suite verifying auth, CSV cleaning, categorisation, analytics, budgets, exports, and frontend asset serving. |
| `frontend/index.html` | Single-page application HTML layout with Auth screen and Sidebar Dashboard shell. |
| `frontend/css/styles.css` | Responsive styling for KPI cards, charts, tables, alert banners, and mobile sidebar drawer. |
| `frontend/js/api.js` | Fetch wrapper, INR (`₹`) currency formatter, XSS HTML escaping, and toast notification helper. |
| `frontend/js/auth.js` | Login, registration, logout, and session restoration UI logic. |
| `frontend/js/charts.js` | Chart.js rendering for Spending by Category, Monthly Spending Trends, and Top 10 Merchants. |
| `frontend/js/transactions.js` | CSV upload form, sample loader, search/filter controls, inline category editor, and delete handler. |
| `frontend/js/budgets.js` | Monthly budget form, live progress bar, and 80%/100% alert banners. |
| `frontend/js/main.js` | Main controller connecting sidebar navigation, month filter, dashboard rendering, and CSV/PDF export triggers. |

---

## How to Run Locally

1. Activate the virtual environment (or create one with `python -m venv .venv` and install `pip install -r requirements.txt`):
   ```powershell
   .venv\Scripts\Activate.ps1
   ```
2. Start the Flask server from the project root:
   ```powershell
   python -m backend.app
   ```
3. Open **http://127.0.0.1:5000** in your browser.
4. Create an account, click **Load Sample Data** (or upload your own `.csv` file), and explore the dashboard!

## Running Tests

```powershell
.venv\Scripts\python -m pytest -v
```
