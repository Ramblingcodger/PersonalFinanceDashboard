"""
database.py - SQLite database connection and automatic schema setup.
Creates all tables automatically on startup if they do not exist yet.
"""

import sqlite3
from flask import current_app, has_app_context
from backend.config import DATABASE_PATH


def get_db_connection(db_path=None):
    """Open a SQLite connection with row_factory enabled so rows behave like dicts."""
    if db_path:
        path = db_path
    elif has_app_context() and current_app.config.get("DATABASE_PATH"):
        path = current_app.config["DATABASE_PATH"]
    else:
        path = DATABASE_PATH
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path=None):
    """Create the database file and all required tables automatically if missing."""
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()

        # Users table: stores account details and salted password hashes
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )

        # Transactions table: each transaction belongs to a specific user
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                txn_date TEXT NOT NULL,
                description TEXT NOT NULL,
                merchant TEXT NOT NULL,
                txn_type TEXT NOT NULL CHECK(txn_type IN ('Credit', 'Debit')),
                amount REAL NOT NULL CHECK(amount >= 0),
                category TEXT NOT NULL,
                payment_mode TEXT NOT NULL DEFAULT 'UPI',
                is_unusual INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            );
            """
        )

        # Monthly budgets table: stores one monthly spending limit per user per YYYY-MM month
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                month TEXT NOT NULL,
                budget_limit REAL NOT NULL CHECK(budget_limit > 0),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(user_id, month),
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            );
            """
        )

        # Helpful indexes for faster user-scoped filtering and dashboard aggregation
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_txn_user_date ON transactions (user_id, txn_date);"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_txn_user_category ON transactions (user_id, category);"
        )

        conn.commit()
    finally:
        conn.close()
