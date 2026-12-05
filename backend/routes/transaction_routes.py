"""
transaction_routes.py - Endpoints for uploading bank/UPI CSV statements,
loading sample data, searching/filtering transactions, and editing categories.
"""

import os
import re
from datetime import datetime
from flask import Blueprint, jsonify, request
from backend.auth import get_current_user_id, login_required
from backend.config import CATEGORIES, SAMPLE_CSV_PATH, TRANSACTION_TYPES
from backend.csv_processor import (
    categorise_transaction,
    extract_merchant,
    parse_and_clean_csv,
    parse_payment_sms,
    refresh_unusual_flags,
)
from backend.database import ensure_user_webhook_token, get_db_connection

DATE_REGEX = re.compile(r"^\d{4}-\d{2}-\d{2}$")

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


@transactions_bp.route("", methods=["POST"])
@login_required
def create_transaction():
    """Allow a user to manually add a single transaction (no CSV required)."""
    data = request.get_json(silent=True) or {}
    txn_date = str(data.get("txn_date", "")).strip()
    description = re.sub(r"\s+", " ", str(data.get("description", ""))).strip()
    txn_type = str(data.get("txn_type", "Debit")).strip().title()
    payment_mode = str(data.get("payment_mode", "UPI")).strip() or "UPI"
    requested_cat = str(data.get("category", "")).strip()

    if not DATE_REGEX.match(txn_date):
        return jsonify({"error": "Please select a valid date (YYYY-MM-DD)."}), 400
    if not description:
        return jsonify({"error": "Please enter a description or merchant name."}), 400
    if txn_type not in TRANSACTION_TYPES:
        return jsonify({"error": "Transaction type must be Credit or Debit."}), 400

    try:
        amount = round(float(data.get("amount")), 2)
    except (TypeError, ValueError):
        return jsonify({"error": "Amount must be a valid positive number."}), 400
    if amount <= 0:
        return jsonify({"error": "Amount must be greater than ₹0."}), 400

    if requested_cat and requested_cat != "Auto":
        if requested_cat not in CATEGORIES:
            return jsonify({"error": f"Invalid category. Choose one of: {', '.join(CATEGORIES)}."}), 400
        category = requested_cat
    else:
        category = categorise_transaction(description, txn_type)

    record = {
        "txn_date": txn_date,
        "description": description[:255],
        "merchant": extract_merchant(description),
        "txn_type": txn_type,
        "amount": amount,
        "category": category,
        "payment_mode": payment_mode[:30],
    }

    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        threshold = _insert_transactions(conn, user_id, [record])
        created = conn.execute(
            """
            SELECT id, txn_date, description, merchant, txn_type, amount, category, payment_mode, is_unusual
            FROM transactions
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        return (
            jsonify(
                {
                    "message": f"Added {txn_type.lower()} of ₹{amount:,.2f} ({category}).",
                    "transaction": dict(created),
                    "unusual_threshold": threshold,
                }
            ),
            201,
        )
    finally:
        conn.close()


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


@transactions_bp.route("/live-status", methods=["GET"])
@login_required
def live_status():
    """Lightweight endpoint polled by the frontend to detect newly arrived live transactions."""
    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        agg = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(MAX(id), 0) AS max_id FROM transactions WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        latest_row = conn.execute(
            """
            SELECT id, txn_date, merchant, txn_type, amount, category, payment_mode
            FROM transactions
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        return jsonify(
            {
                "count": int(agg["cnt"]),
                "latest_id": int(agg["max_id"]),
                "latest_txn": dict(latest_row) if latest_row else None,
            }
        )
    finally:
        conn.close()


@transactions_bp.route("/webhook-info", methods=["GET"])
@login_required
def webhook_info():
    """Return the logged-in user's personal webhook token for live payment simulation."""
    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        token = ensure_user_webhook_token(conn, user_id)
        return jsonify({"webhook_token": token})
    finally:
        conn.close()


@transactions_bp.route("/parse-sms", methods=["POST"])
@login_required
def parse_sms_transaction():
    """Parse a raw bank or UPI SMS alert and save it as a live transaction."""
    data = request.get_json(silent=True) or {}
    sms_text = str(data.get("sms_text", ""))
    try:
        record = parse_payment_sms(sms_text)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        threshold = _insert_transactions(conn, user_id, [record])
        created = conn.execute(
            """
            SELECT id, txn_date, description, merchant, txn_type, amount, category, payment_mode, is_unusual
            FROM transactions WHERE user_id = ? ORDER BY id DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        return (
            jsonify(
                {
                    "message": f"Read SMS & added {record['txn_type']} of ₹{record['amount']:,.2f} at {record['merchant']} ({record['category']}).",
                    "transaction": dict(created),
                    "unusual_threshold": threshold,
                }
            ),
            201,
        )
    finally:
        conn.close()


@transactions_bp.route("/live-webhook", methods=["POST"])
def live_webhook():
    """
    Receive an incoming live online payment event (via active session OR X-Webhook-Token).
    Supports either { sms_text } or structured { description, amount, txn_type, payment_mode, txn_date }.
    """
    data = request.get_json(silent=True) or {}
    user_id = get_current_user_id()

    conn = get_db_connection()
    try:
        if not user_id:
            token = (request.headers.get("X-Webhook-Token") or "").strip()
            if not token:
                return jsonify({"error": "Authentication or X-Webhook-Token header required."}), 401
            row = conn.execute(
                "SELECT id FROM users WHERE webhook_token = ?", (token,)
            ).fetchone()
            if not row:
                return jsonify({"error": "Invalid webhook token."}), 401
            user_id = row["id"]

        if data.get("sms_text"):
            try:
                record = parse_payment_sms(str(data["sms_text"]))
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
        else:
            description = re.sub(r"\s+", " ", str(data.get("description", ""))).strip()
            txn_type = str(data.get("txn_type", "Debit")).strip().title()
            payment_mode = str(data.get("payment_mode", "UPI")).strip() or "UPI"
            txn_date = str(data.get("txn_date") or datetime.now().strftime("%Y-%m-%d")).strip()

            if not description:
                return jsonify({"error": "Provide either sms_text or description + amount."}), 400
            if not DATE_REGEX.match(txn_date):
                return jsonify({"error": "txn_date must be YYYY-MM-DD."}), 400
            if txn_type not in TRANSACTION_TYPES:
                return jsonify({"error": "txn_type must be Credit or Debit."}), 400
            try:
                amount = round(float(data.get("amount")), 2)
            except (TypeError, ValueError):
                return jsonify({"error": "amount must be a valid positive number."}), 400
            if amount <= 0:
                return jsonify({"error": "amount must be greater than ₹0."}), 400

            merchant = extract_merchant(description)
            category = categorise_transaction(f"{merchant} {description}", txn_type)
            record = {
                "txn_date": txn_date,
                "description": description[:255],
                "merchant": merchant,
                "txn_type": txn_type,
                "amount": amount,
                "category": category,
                "payment_mode": payment_mode[:30],
            }

        threshold = _insert_transactions(conn, user_id, [record])
        created = conn.execute(
            """
            SELECT id, txn_date, description, merchant, txn_type, amount, category, payment_mode, is_unusual
            FROM transactions WHERE user_id = ? ORDER BY id DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        return (
            jsonify(
                {
                    "message": f"Live payment received: ₹{record['amount']:,.2f} at {record['merchant']} ({record['category']}).",
                    "transaction": dict(created),
                    "unusual_threshold": threshold,
                }
            ),
            201,
        )
    finally:
        conn.close()
