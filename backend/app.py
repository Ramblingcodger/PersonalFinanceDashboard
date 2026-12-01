"""
app.py - Main Flask application entry point.
Initializes the SQLite database automatically, registers API blueprints,
and serves the separated frontend HTML/CSS/JS assets.
"""

import os
from flask import Flask, jsonify, send_from_directory
from backend.config import FRONTEND_DIR, MAX_CONTENT_LENGTH, SECRET_KEY
from backend.database import init_db
from backend.routes.auth_routes import auth_bp
from backend.routes.budget_routes import budgets_bp
from backend.routes.dashboard_routes import dashboard_bp
from backend.routes.export_routes import export_bp
from backend.routes.transaction_routes import transactions_bp


def create_app(test_config=None):
    """Create and configure the Flask application instance."""
    app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")
    app.config["SECRET_KEY"] = SECRET_KEY
    app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    if test_config:
        app.config.update(test_config)

    # Ensure database and tables exist automatically on startup
    init_db(app.config.get("DATABASE_PATH"))

    # Register modular API blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(transactions_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(budgets_bp)
    app.register_blueprint(export_bp)

    @app.route("/api/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok"})

    @app.route("/", methods=["GET"])
    def serve_index():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.errorhandler(413)
    def file_too_large(_err):
        return jsonify({"error": "Uploaded file is too large (max 5 MB)."}), 413

    return app


if __name__ == "__main__":
    application = create_app()
    port = int(os.environ.get("PORT", 5000))
    application.run(host="127.0.0.1", port=port, debug=True)
