"""
auth_routes.py - REST API endpoints for user registration, login, logout, and session status.
"""

from flask import Blueprint, jsonify, request, session
from backend.auth import (
    get_current_user_id,
    hash_password,
    login_required,
    validate_email,
    verify_password,
)
from backend.database import get_db_connection

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.route("/register", methods=["POST"])
def register():
    """Register a new user account and start an authenticated session."""
    data = request.get_json(silent=True) or {}
    full_name = str(data.get("full_name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if len(full_name) < 2:
        return jsonify({"error": "Full name must be at least 2 characters."}), 400
    if not validate_email(email):
        return jsonify({"error": "Please enter a valid email address."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters."}), 400

    conn = get_db_connection()
    try:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            return jsonify({"error": "An account with this email already exists."}), 409

        pw_hash = hash_password(password)
        cursor = conn.execute(
            "INSERT INTO users (full_name, email, password_hash) VALUES (?, ?, ?)",
            (full_name, email, pw_hash),
        )
        conn.commit()
        user_id = cursor.lastrowid

        session.clear()
        session["user_id"] = user_id
        session["full_name"] = full_name
        session["email"] = email

        return (
            jsonify(
                {
                    "message": "Account created successfully.",
                    "user": {"id": user_id, "full_name": full_name, "email": email},
                }
            ),
            201,
        )
    finally:
        conn.close()


@auth_bp.route("/login", methods=["POST"])
def login():
    """Authenticate an existing user by email and password."""
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    conn = get_db_connection()
    try:
        user = conn.execute(
            "SELECT id, full_name, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()

        if not user or not verify_password(user["password_hash"], password):
            return jsonify({"error": "Invalid email or password."}), 401

        session.clear()
        session["user_id"] = user["id"]
        session["full_name"] = user["full_name"]
        session["email"] = user["email"]

        return jsonify(
            {
                "message": "Logged in successfully.",
                "user": {
                    "id": user["id"],
                    "full_name": user["full_name"],
                    "email": user["email"],
                },
            }
        )
    finally:
        conn.close()


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Clear the active user session."""
    session.clear()
    return jsonify({"message": "Logged out successfully."})


@auth_bp.route("/me", methods=["GET"])
@login_required
def me():
    """Return details for the currently logged-in user."""
    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        user = conn.execute(
            "SELECT id, full_name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if not user:
            session.clear()
            return jsonify({"error": "Session expired. Please log in again."}), 401
        return jsonify({"user": dict(user)})
    finally:
        conn.close()
