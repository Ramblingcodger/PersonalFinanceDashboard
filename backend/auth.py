"""
auth.py - Authentication helpers for user registration, login, and route protection.
Uses Werkzeug PBKDF2 password hashing and Flask sessions.
"""

import re
from functools import wraps
from flask import jsonify, session
from werkzeug.security import check_password_hash, generate_password_hash

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_email(email: str) -> bool:
    """Check whether the provided email has a basic valid format."""
    return bool(email and EMAIL_REGEX.match(email.strip().lower()))


def hash_password(password: str) -> str:
    """Create a salted password hash using Werkzeug's secure PBKDF2 implementation."""
    return generate_password_hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a plaintext password against its stored hash."""
    return check_password_hash(password_hash, password)


def get_current_user_id():
    """Return the logged-in user's ID from the Flask session, or None."""
    return session.get("user_id")


def login_required(view_func):
    """Decorator that blocks unauthenticated API requests with HTTP 401."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"error": "Authentication required. Please log in."}), 401
        return view_func(*args, **kwargs)

    return wrapped
