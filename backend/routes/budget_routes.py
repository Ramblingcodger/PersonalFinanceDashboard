"""
budget_routes.py - Monthly budget management and 80% / 100% spending alert status.
"""

import re
from datetime import datetime
from flask import Blueprint, jsonify, request
from backend.auth import get_current_user_id, login_required
from backend.config import BUDGET_LIMIT_THRESHOLD, BUDGET_WARNING_THRESHOLD
from backend.database import get_db_connection

budgets_bp = Blueprint("budgets", __name__, url_prefix="/api/budgets")
MONTH_REGEX = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def build_budget_status(conn, user_id: int, month: str) -> dict:
    """Compute spent amount, percentage used, and 80%/100% alert status for a month."""
    budget_row = conn.execute(
        "SELECT budget_limit, updated_at FROM budgets WHERE user_id = ? AND month = ?",
        (user_id, month),
    ).fetchone()

    spent_row = conn.execute(
        """
        SELECT COALESCE(SUM(amount), 0) AS total_spent
        FROM transactions
        WHERE user_id = ? AND txn_type = 'Debit' AND substr(txn_date, 1, 7) = ?
        """,
        (user_id, month),
    ).fetchone()

    spent = round(float(spent_row["total_spent"]), 2)
    budget_limit = round(float(budget_row["budget_limit"]), 2) if budget_row else None

    if budget_limit and budget_limit > 0:
        percentage = round((spent / budget_limit) * 100.0, 1)
        remaining = round(budget_limit - spent, 2)
        if percentage >= BUDGET_LIMIT_THRESHOLD:
            alert_level = "exceeded_100"
            alert_message = (
                f"Budget Alert (100%+): You have spent ₹{spent:,.2f} of your "
                f"₹{budget_limit:,.2f} budget for {month} ({percentage:.1f}%)."
            )
        elif percentage >= BUDGET_WARNING_THRESHOLD:
            alert_level = "warning_80"
            alert_message = (
                f"Budget Warning (80%+): You have used {percentage:.1f}% of your "
                f"₹{budget_limit:,.2f} budget for {month} (₹{remaining:,.2f} remaining)."
            )
        else:
            alert_level = "ok"
            alert_message = (
                f"On track: {percentage:.1f}% used of your ₹{budget_limit:,.2f} budget for {month}."
            )
    else:
        percentage = 0.0
        remaining = None
        alert_level = "unset"
        alert_message = f"No monthly budget set for {month} yet."

    return {
        "month": month,
        "budget_limit": budget_limit,
        "spent": spent,
        "remaining": remaining,
        "percentage": percentage,
        "alert_level": alert_level,
        "alert_message": alert_message,
    }


@budgets_bp.route("", methods=["GET"])
@login_required
def get_budget():
    """Return budget status for the requested month (or latest active month) and all saved budgets."""
    user_id = get_current_user_id()
    month = request.args.get("month", "").strip()

    conn = get_db_connection()
    try:
        if not month:
            latest = conn.execute(
                "SELECT MAX(substr(txn_date, 1, 7)) AS latest_month FROM transactions WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            month = (
                latest["latest_month"]
                if latest and latest["latest_month"]
                else datetime.now().strftime("%Y-%m")
            )

        if not MONTH_REGEX.match(month):
            return jsonify({"error": "Month must be in YYYY-MM format."}), 400

        status = build_budget_status(conn, user_id, month)

        saved_rows = conn.execute(
            "SELECT month, budget_limit, updated_at FROM budgets WHERE user_id = ? ORDER BY month DESC",
            (user_id,),
        ).fetchall()
        saved_budgets = [build_budget_status(conn, user_id, row["month"]) for row in saved_rows]

        return jsonify({"current": status, "history": saved_budgets})
    finally:
        conn.close()


@budgets_bp.route("", methods=["POST"])
@login_required
def set_budget():
    """Create or update a monthly budget for the logged-in user."""
    data = request.get_json(silent=True) or {}
    month = str(data.get("month", "")).strip()
    raw_limit = data.get("budget_limit")

    if not MONTH_REGEX.match(month):
        return jsonify({"error": "Please choose a valid month in YYYY-MM format."}), 400

    try:
        budget_limit = round(float(raw_limit), 2)
    except (TypeError, ValueError):
        return jsonify({"error": "Budget amount must be a valid positive number."}), 400

    if budget_limit <= 0:
        return jsonify({"error": "Budget amount must be greater than ₹0."}), 400

    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        conn.execute(
            """
            INSERT INTO budgets (user_id, month, budget_limit, updated_at)
            VALUES (?, ?, ?, datetime('now'))
            ON CONFLICT(user_id, month) DO UPDATE SET
                budget_limit = excluded.budget_limit,
                updated_at = datetime('now')
            """,
            (user_id, month, budget_limit),
        )
        conn.commit()
        status = build_budget_status(conn, user_id, month)
        return jsonify({"message": f"Monthly budget saved for {month}.", "budget": status})
    finally:
        conn.close()


@budgets_bp.route("/<string:month>", methods=["DELETE"])
@login_required
def delete_budget(month: str):
    """Remove a saved monthly budget for the logged-in user."""
    if not MONTH_REGEX.match(month):
        return jsonify({"error": "Month must be in YYYY-MM format."}), 400

    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        cursor = conn.execute(
            "DELETE FROM budgets WHERE user_id = ? AND month = ?",
            (user_id, month),
        )
        conn.commit()
        if cursor.rowcount == 0:
            return jsonify({"error": f"No saved budget found for {month}."}), 404
        return jsonify({"message": f"Removed saved budget for {month}."})
    finally:
        conn.close()
