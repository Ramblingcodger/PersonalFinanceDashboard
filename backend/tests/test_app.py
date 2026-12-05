"""
test_app.py - End-to-end pytest suite covering authentication, CSV validation/cleaning,
auto-categorisation, manual category updates, dashboard analytics, budgets (80%/100% alerts),
search/filtering, unusual transaction detection, and CSV/PDF export.
"""

import io
import os
import pytest
from backend.app import create_app
from backend.csv_processor import categorise_transaction, parse_and_clean_csv


@pytest.fixture
def client(tmp_path):
    """Create a Flask test client backed by a fresh temporary SQLite database."""
    db_file = os.path.join(tmp_path, "test_finance.db")
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": db_file,
            "SECRET_KEY": "test-secret-key",
        }
    )
    with app.test_client() as test_client:
        yield test_client


def register_and_login(client, full_name="Aarav Sharma", email="aarav@example.com", password="password123"):
    """Helper to register a user and keep their authenticated session cookie."""
    resp = client.post(
        "/api/auth/register",
        json={"full_name": full_name, "email": email, "password": password},
    )
    assert resp.status_code == 201
    return resp.get_json()["user"]


def test_auth_flow_and_protection(client):
    # Unauthenticated requests should be blocked
    assert client.get("/api/dashboard/summary").status_code == 401
    assert client.get("/api/transactions").status_code == 401

    # Register
    user = register_and_login(client)
    assert user["email"] == "aarav@example.com"

    # Duplicate email should fail
    dup = client.post(
        "/api/auth/register",
        json={"full_name": "Dup", "email": "aarav@example.com", "password": "password123"},
    )
    assert dup.status_code == 409

    # Logout clears session
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # Wrong password rejected
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "aarav@example.com", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    # Correct login succeeds
    good_login = client.post(
        "/api/auth/login",
        json={"email": "aarav@example.com", "password": "password123"},
    )
    assert good_login.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_csv_validation_and_cleaning():
    # Empty CSV rejected
    with pytest.raises(ValueError, match="empty"):
        parse_and_clean_csv(b"")

    # Missing required columns rejected
    with pytest.raises(ValueError, match="missing required columns"):
        parse_and_clean_csv(b"ColA,ColB\n1,2\n")

    # Dirty CSV with INR formatting, spaces, mixed dates, and one bad row cleaned properly
    dirty_csv = (
        "Date,Narration,Debit,Credit,Mode\n"
        "05-11-2026,  UPI/SWIGGY/order12@okicici ,\"₹1,250.50\",,UPI\n"
        "2026-11-01,Salary Credit - Acme Corp,,\"INR 60,000.00\",NEFT\n"
        "bad-date,Broken Row,100,,UPI\n"
    ).encode("utf-8")

    records, summary = parse_and_clean_csv(dirty_csv)
    assert summary["total_rows"] == 3
    assert summary["imported_rows"] == 2
    assert summary["skipped_rows"] == 1
    assert records[0]["txn_date"] == "2026-11-05"
    assert records[0]["merchant"] == "Swiggy"
    assert records[0]["amount"] == 1250.50
    assert records[0]["category"] == "Food"
    assert records[1]["txn_type"] == "Credit"
    assert records[1]["amount"] == 60000.00


def test_auto_categorisation_all_seven_categories():
    assert categorise_transaction("UPI/ZOMATO/dinner@ybl", "Debit") == "Food"
    assert categorise_transaction("INDIGO AIRLINES BOOKING", "Debit") == "Travel"
    assert categorise_transaction("AMAZON PAY INDIA", "Debit") == "Shopping"
    assert categorise_transaction("BESCOM ELECTRICITY BILL", "Debit") == "Bills"
    assert categorise_transaction("UDEMY COURSE PYTHON", "Debit") == "Education"
    assert categorise_transaction("NETFLIX INDIA SUBSCRIPTION", "Debit") == "Entertainment"
    assert categorise_transaction("APOLLO PHARMACY", "Debit") == "Other"


def test_upload_sample_dashboard_and_manual_recategorise(client):
    register_and_login(client)

    # Non-CSV upload rejected
    bad_upload = client.post(
        "/api/transactions/upload",
        data={"file": (io.BytesIO(b"hello"), "notes.txt")},
        content_type="multipart/form-data",
    )
    assert bad_upload.status_code == 400

    # Load built-in sample data
    sample_resp = client.post("/api/transactions/load-sample")
    assert sample_resp.status_code == 201
    assert sample_resp.get_json()["summary"]["imported_rows"] > 30

    # Check dashboard KPIs, trends, top 10 merchants, and unusual detection
    dash = client.get("/api/dashboard/summary").get_json()
    assert dash["total_income"] > 0
    assert dash["total_expenses"] > 0
    assert dash["savings"] == round(dash["total_income"] - dash["total_expenses"], 2)
    assert len(dash["spending_by_category"]) == 7
    assert len(dash["monthly_trends"]) >= 4
    assert 1 <= len(dash["top_merchants"]) <= 10
    assert len(dash["unusual_transactions"]) >= 2

    # Search and filter
    swiggy_res = client.get("/api/transactions?search=Swiggy&category=Food").get_json()
    assert swiggy_res["count"] >= 3

    unusual_res = client.get("/api/transactions?unusual_only=true").get_json()
    assert unusual_res["count"] >= 2

    # Manually change category
    first_txn_id = swiggy_res["transactions"][0]["id"]
    patch_resp = client.patch(
        f"/api/transactions/{first_txn_id}/category",
        json={"category": "Entertainment"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.get_json()["transaction"]["category"] == "Entertainment"

    # Invalid category rejected
    bad_patch = client.patch(
        f"/api/transactions/{first_txn_id}/category",
        json={"category": "InvalidCat"},
    )
    assert bad_patch.status_code == 400


def test_monthly_budget_alerts_80_and_100(client):
    register_and_login(client)

    csv_data = (
        "Date,Description,Type,Amount,Payment_Mode\n"
        "2026-11-01,Salary Credit,Credit,50000,NEFT\n"
        "2026-11-05,UPI/BIGBASKET/food@okicici,Debit,8500,UPI\n"
    ).encode("utf-8")
    upload_resp = client.post(
        "/api/transactions/upload",
        data={"file": (io.BytesIO(csv_data), "nov.csv")},
        content_type="multipart/form-data",
    )
    assert upload_resp.status_code == 201

    # Budget 10,000 -> 8,500 spent = 85% -> warning_80
    resp_80 = client.post("/api/budgets", json={"month": "2026-11", "budget_limit": 10000})
    assert resp_80.status_code == 200
    assert resp_80.get_json()["budget"]["alert_level"] == "warning_80"

    # Budget 8,000 -> 8,500 spent = 106.3% -> exceeded_100
    resp_100 = client.post("/api/budgets", json={"month": "2026-11", "budget_limit": 8000})
    assert resp_100.status_code == 200
    assert resp_100.get_json()["budget"]["alert_level"] == "exceeded_100"

    # Budget 20,000 -> 8,500 spent = 42.5% -> ok
    resp_ok = client.post("/api/budgets", json={"month": "2026-11", "budget_limit": 20000})
    assert resp_ok.status_code == 200
    assert resp_ok.get_json()["budget"]["alert_level"] == "ok"

    # Delete saved monthly budget
    del_resp = client.delete("/api/budgets/2026-11")
    assert del_resp.status_code == 200
    after_del = client.get("/api/budgets?month=2026-11").get_json()
    assert after_del["current"]["alert_level"] == "unset"
    assert after_del["history"] == []


def test_export_csv_and_pdf_and_user_isolation(client):
    register_and_login(client, full_name="User One", email="user1@example.com")
    client.post("/api/transactions/load-sample")

    # Export CSV
    csv_resp = client.get("/api/export/csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.content_type
    assert "Amount (INR)" in csv_resp.get_data(as_text=True)

    # Export PDF
    pdf_resp = client.get("/api/export/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content_type == "application/pdf"
    assert pdf_resp.get_data().startswith(b"%PDF")

    # Logout and register User Two -> must see 0 transactions
    client.post("/api/auth/logout")
    register_and_login(client, full_name="User Two", email="user2@example.com")
    user2_txns = client.get("/api/transactions").get_json()
    assert user2_txns["count"] == 0


def test_frontend_static_assets_served(client):
    for path in (
        "/",
        "/css/styles.css",
        "/js/main.js",
        "/js/api.js",
        "/js/auth.js",
        "/js/charts.js",
        "/js/transactions.js",
        "/js/budgets.js",
        "/js/live.js",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"Expected 200 for {path}, got {resp.status_code}"


def test_manual_add_transaction(client):
    register_and_login(client)

    # Auto-categorised manual expense
    resp = client.post(
        "/api/transactions",
        json={
            "txn_date": "2026-12-05",
            "description": "UPI/SWIGGY/lunch@okicici",
            "txn_type": "Debit",
            "amount": 450.0,
            "payment_mode": "UPI",
            "category": "Auto",
        },
    )
    assert resp.status_code == 201
    txn = resp.get_json()["transaction"]
    assert txn["merchant"] == "Swiggy"
    assert txn["category"] == "Food"
    assert txn["amount"] == 450.0

    # Manual income entry
    inc = client.post(
        "/api/transactions",
        json={
            "txn_date": "2026-12-01",
            "description": "Freelance Design Project",
            "txn_type": "Credit",
            "amount": 15000.0,
            "payment_mode": "NetBanking",
        },
    )
    assert inc.status_code == 201

    dash = client.get("/api/dashboard/summary").get_json()
    assert dash["total_income"] == 15000.0
    assert dash["total_expenses"] == 450.0
    assert dash["savings"] == 14550.0


def test_live_sms_parser_and_webhook_sync(client):
    register_and_login(client)

    # 1. Parse Bank/UPI SMS alert while logged in
    sms_resp = client.post(
        "/api/transactions/parse-sms",
        json={
            "sms_text": "Rs. 640.00 debited from A/c **4521 on 05-12-2026 to VPA zomato@okicici (UPI Ref 998811)."
        },
    )
    assert sms_resp.status_code == 201
    sms_txn = sms_resp.get_json()["transaction"]
    assert sms_txn["merchant"] == "Zomato"
    assert sms_txn["category"] == "Food"
    assert sms_txn["payment_mode"] == "UPI"
    assert sms_txn["amount"] == 640.0

    # 2. Fetch personal webhook token, then simulate an external webhook call after logging out
    token = client.get("/api/transactions/webhook-info").get_json()["webhook_token"]
    assert len(token) >= 16

    client.post("/api/auth/logout")

    # Invalid token rejected
    bad_hook = client.post(
        "/api/transactions/live-webhook",
        headers={"X-Webhook-Token": "wrong-token"},
        json={"sms_text": "INR 500 spent at Amazon"},
    )
    assert bad_hook.status_code == 401

    # Valid token succeeds externally without browser session
    hook_resp = client.post(
        "/api/transactions/live-webhook",
        headers={"X-Webhook-Token": token},
        json={"sms_text": "INR 2,499.00 spent on HDFC Card xx8812 at AMAZON PAY INDIA on 05-12-2026."},
    )
    assert hook_resp.status_code == 201
    hook_txn = hook_resp.get_json()["transaction"]
    assert hook_txn["category"] == "Shopping"
    assert hook_txn["payment_mode"] == "Card"
    assert hook_txn["amount"] == 2499.0

    # 3. Log back in and verify live-status reflects latest transaction
    client.post(
        "/api/auth/login",
        json={"email": "aarav@example.com", "password": "password123"},
    )
    live = client.get("/api/transactions/live-status").get_json()
    assert live["count"] == 2
    assert live["latest_id"] == hook_txn["id"]



