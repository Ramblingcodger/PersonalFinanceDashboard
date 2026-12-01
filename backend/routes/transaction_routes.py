"""
transaction_routes.py - Endpoints for uploading bank/UPI CSV statements,
loading sample data, searching/filtering transactions, and editing categories.
"""

import os
from flask import Blueprint, jsonify, request
from backend.auth import get_current_user_id, login_required
from backend.config import CATEGORIES, SAMPLE_CSV_PATH
from backend.csv_processor import parse_and_clean_csv, refresh_unusual_flags
from backend.database import get_db_connection

transactions_bp = Blueprint("transactions", __name__, url_prefix="/api/transactions")


def _insert_transactions(conn, user_id: int, records: list[dict]):
    """Bulk-insert cleaned transactions for a user and recalculate unusual flags."""
    conn.executemany(
        """
        INSERT INTO transactions (
            user_id, txn_date, description, merchant, txn_type, amount, category, payment_mode
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                user_id,
                r["txn_date"],
                r["description"],
                r["merchant"],
                r["txn_type"],
                r["amount"],
                r["category"],
                r["payment_mode"],
            )
            for r in records
        ],
    )
    conn.commit()
    return refresh_unusual_flags(conn, user_id)


@transactions_bp.route("/upload", methods=["POST"])
@login_required
def upload_csv():
    """Validate, clean, categorise, and save transactions from an uploaded CSV file."""
    if "file" not in request.files:
        return jsonify({"error": "No CSV file provided."}), 400

    uploaded_file = request.files["file"]
    filename = (uploaded_file.filename or "").strip()
    if not filename:
        return jsonify({"error": "Please select a CSV file to upload."}), 400
    if not filename.lower().endswith(".csv"):
        return jsonify({"error": "Only .csv files are supported."}), 400

    file_bytes = uploaded_file.read()
    try:
        records, summary = parse_and_clean_csv(file_bytes)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        threshold = _insert_transactions(conn, user_id, records)
    finally:
        conn.close()

    return (
        jsonify(
            {
                "message": f"Successfully imported {summary['imported_rows']} transactions.",
                "summary": summary,
                "unusual_threshold": threshold,
            }
        ),
        201,
    )


@transactions_bp.route("/load-sample", methods=["POST"])
@login_required
def load_sample_data():
    """Load the built-in sample Indian bank & UPI statement for testing."""
    if not os.path.exists(SAMPLE_CSV_PATH):
        return jsonify({"error": "Sample CSV file not found on server."}), 404

    with open(SAMPLE_CSV_PATH, "rb") as f:
        file_bytes = f.read()

    records, summary = parse_and_clean_csv(file_bytes)
    user_id = get_current_user_id()

    conn = get_db_connection()
    try:
        threshold = _insert_transactions(conn, user_id, records)
    finally:
        conn.close()

    return (
        jsonify(
            {
                "message": f"Loaded {summary['imported_rows']} sample transactions.",
                "summary": summary,
                "unusual_threshold": threshold,
            }
        ),
        201,
    )


@transactions_bp.route("", methods=["GET"])
@login_required
def list_transactions():
    """Return user's transactions with optional search, category, type, month, and unusual filters."""
    user_id = get_current_user_id()
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    txn_type = request.args.get("txn_type", "").strip()
    month = request.args.get("month", "").strip()
    unusual_only = request.args.get("unusual_only", "").strip().lower() == "true"
    sort_by = request.args.get("sort_by", "date_desc").strip()

    query = """
        SELECT id, txn_date, description, merchant, txn_type, amount, category, payment_mode, is_unusual
        FROM transactions
        WHERE user_id = ?
    """
    params = [user_id]

    if search:
        like_term = f"%{search}%"
        query += " AND (description LIKE ? OR merchant LIKE ? OR payment_mode LIKE ?)"
        params.extend([like_term, like_term, like_term])

    if category and category in CATEGORIES:
        query += " AND category = ?"
        params.append(category)

    if txn_type in ("Credit", "Debit"):
        query += " AND txn_type = ?"
        params.append(txn_type)

    if month:
        query += " AND substr(txn_date, 1, 7) = ?"
        params.append(month)

    if unusual_only:
        query += " AND is_unusual = 1"

    sort_clauses = {
        "date_desc": "txn_date DESC, id DESC",
        "date_asc": "txn_date ASC, id ASC",
        "amount_desc": "amount DESC, txn_date DESC",
        "amount_asc": "amount ASC, txn_date DESC",
    }
    order_clause = sort_clauses.get(sort_by, "txn_date DESC, id DESC")
    query += f" ORDER BY {order_clause}"

    conn = get_db_connection()
    try:
        rows = conn.execute(query, params).fetchall()
        transactions = [dict(r) for r in rows]
        return jsonify({"transactions": transactions, "count": len(transactions)})
    finally:
        conn.close()


@transactions_bp.route("/<int:txn_id>/category", methods=["PATCH"])
@login_required
def update_category(txn_id: int):
    """Allow the user to manually reassign a transaction's category."""
    data = request.get_json(silent=True) or {}
    new_category = str(data.get("category", "")).strip()

    if new_category not in CATEGORIES:
        return (
            jsonify(
                {
                    "error": f"Invalid category. Choose one of: {', '.join(CATEGORIES)}."
                }
            ),
            400,
        )

    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        cursor = conn.execute(
            "UPDATE transactions SET category = ? WHERE id = ? AND user_id = ?",
            (new_category, txn_id, user_id),
        )
        conn.commit()
        if cursor.rowcount == 0:
            return jsonify({"error": "Transaction not found."}), 404

        updated = conn.execute(
            """
            SELECT id, txn_date, description, merchant, txn_type, amount, category, payment_mode, is_unusual
            FROM transactions WHERE id = ? AND user_id = ?
            """,
            (txn_id, user_id),
        ).fetchone()
        return jsonify({"message": "Category updated.", "transaction": dict(updated)})
    finally:
        conn.close()


@transactions_bp.route("/<int:txn_id>", methods=["DELETE"])
@login_required
def delete_transaction(txn_id: int):
    """Delete a single transaction belonging to the logged-in user."""
    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        cursor = conn.execute(
            "DELETE FROM transactions WHERE id = ? AND user_id = ?",
            (txn_id, user_id),
        )
        conn.commit()
        if cursor.rowcount == 0:
            return jsonify({"error": "Transaction not found."}), 404
        refresh_unusual_flags(conn, user_id)
        return jsonify({"message": "Transaction deleted."})
    finally:
        conn.close()


@transactions_bp.route("", methods=["DELETE"])
@login_required
def clear_all_transactions():
    """Delete all transactions for the logged-in user (useful when re-importing statements)."""
    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        cursor = conn.execute("DELETE FROM transactions WHERE user_id = ?", (user_id,))
        conn.commit()
        return jsonify({"message": f"Cleared {cursor.rowcount} transactions."})
    finally:
        conn.close()
