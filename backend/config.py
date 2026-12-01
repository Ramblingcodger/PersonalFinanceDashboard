"""
config.py - Central configuration settings for the Personal Finance Dashboard.
Keeps file paths, session settings, allowed categories, and upload rules in one place.
"""

import os

# Base directories
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATABASE_PATH = os.path.join(BASE_DIR, "finance_dashboard.db")
SAMPLE_CSV_PATH = os.path.join(BASE_DIR, "sample_data", "sample_upi_bank_statement.csv")
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

# Security & Session configuration
# In production, set the FLASK_SECRET_KEY environment variable to a long random value.
SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "dev-secret-change-in-production-inr-finance-2026")
MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB maximum CSV upload size

# Allowed transaction categories (exact list from requirements)
CATEGORIES = [
    "Food",
    "Travel",
    "Shopping",
    "Bills",
    "Education",
    "Entertainment",
    "Other",
]

# Allowed transaction types
TRANSACTION_TYPES = ["Credit", "Debit"]

# Budget alert thresholds (percentages)
BUDGET_WARNING_THRESHOLD = 80.0
BUDGET_LIMIT_THRESHOLD = 100.0
