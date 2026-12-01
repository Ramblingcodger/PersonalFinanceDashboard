"""
dashboard_routes.py - Aggregated analytics endpoints for KPIs, categories,
monthly spending trends, Top 10 merchants, budget alerts, and unusual transactions.
"""

from datetime import datetime
import pandas as pd
from flask import Blueprint, jsonify, request
from backend.auth import get_current_user_id, login_required
from backend.config import CATEGORIES
from backend.csv_processor import compute_unusual_threshold
from backend.database import get_db_connection
from backend.routes.budget_routes import build_budget_status

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api/dashboard")


@dashboard_bp.route("/summary", methods=["GET"])
@login_required
def get_dashboard_summary():
    """Return full dashboard analytics for the logged-in user (optionally scoped by month)."""
    user_id = get_current_user_id()
    selected_month = request.args.get("month", "").strip()

    conn = get_db_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, txn_date, description, merchant, txn_type, amount, category, payment_mode, is_unusual
            FROM transactions
            WHERE user_id = ?
            ORDER BY txn_date DESC, id DESC
            """,
            (user_id,),
        ).fetchall()

        if not rows:
            target_month = selected_month or datetime.now().strftime("%Y-%m")
            return jsonify(
                {
                    "total_income": 0.0,
                    "total_expenses": 0.0,
                    "savings": 0.0,
                    "savings_rate": 0.0,
                    "transaction_count": 0,
                    "spending_by_category": [{"category": c, "amount": 0.0} for c in CATEGORIES],
                    "monthly_trends": [],
                    "top_merchants": [],
                    "unusual_transactions": [],
                    "unusual_threshold": None,
                    "available_months": [],
                    "selected_month": selected_month,
                    "budget_status": build_budget_status(conn, user_id, target_month),
                }
            )

        df = pd.DataFrame([dict(r) for r in rows])
        df["amount"] = df["amount"].astype(float)
        df["month"] = df["txn_date"].str.slice(0, 7)

        available_months = sorted(df["month"].unique().tolist(), reverse=True)

        # Monthly trends are always computed across all months so the trend chart stays informative
        monthly_grouped = (
            df.groupby(["month", "txn_type"])["amount"].sum().unstack(fill_value=0.0)
        )
        monthly_trends = []
        for month_key in sorted(monthly_grouped.index.tolist()):
            income_val = round(float(monthly_grouped.loc[month_key].get("Credit", 0.0)), 2)
            expense_val = round(float(monthly_grouped.loc[month_key].get("Debit", 0.0)), 2)
            monthly_trends.append(
                {
                    "month": month_key,
                    "income": income_val,
                    "expenses": expense_val,
                    "savings": round(income_val - expense_val, 2),
                }
            )

        # Scope KPIs, categories, merchants, and unusual list if a specific month is chosen
        scoped_df = df[df["month"] == selected_month] if selected_month else df

        total_income = round(
            float(scoped_df.loc[scoped_df["txn_type"] == "Credit", "amount"].sum()), 2
        )
        total_expenses = round(
            float(scoped_df.loc[scoped_df["txn_type"] == "Debit", "amount"].sum()), 2
        )
        savings = round(total_income - total_expenses, 2)
        savings_rate = round((savings / total_income) * 100.0, 1) if total_income > 0 else 0.0

        debits_df = scoped_df[scoped_df["txn_type"] == "Debit"]

        # Spending by Category across all 7 defined categories
        cat_sums = debits_df.groupby("category")["amount"].sum().to_dict() if not debits_df.empty else {}
        spending_by_category = [
            {"category": cat, "amount": round(float(cat_sums.get(cat, 0.0)), 2)}
            for cat in CATEGORIES
        ]

        # Top 10 Merchants by total spend
        top_merchants = []
        if not debits_df.empty:
            merchant_agg = (
                debits_df.groupby("merchant")
                .agg(total_spent=("amount", "sum"), txn_count=("id", "count"))
                .sort_values(by="total_spent", ascending=False)
                .head(10)
            )
            for merchant_name, row in merchant_agg.iterrows():
                top_merchants.append(
                    {
                        "merchant": str(merchant_name),
                        "total_spent": round(float(row["total_spent"]), 2),
                        "txn_count": int(row["txn_count"]),
                    }
                )

        # Unusual transactions flagged on user's Debit history
        all_debits = df[df["txn_type"] == "Debit"]["amount"].tolist()
        unusual_threshold = compute_unusual_threshold(all_debits)
        unusual_df = scoped_df[scoped_df["is_unusual"] == 1].sort_values(
            by=["amount", "txn_date"], ascending=[False, False]
        )
        unusual_transactions = unusual_df.drop(columns=["month"]).to_dict(orient="records")

        # Budget status uses selected month or latest available transaction month
        budget_month = selected_month or available_months[0]
        budget_status = build_budget_status(conn, user_id, budget_month)

        return jsonify(
            {
                "total_income": total_income,
                "total_expenses": total_expenses,
                "savings": savings,
                "savings_rate": savings_rate,
                "transaction_count": int(len(scoped_df)),
                "spending_by_category": spending_by_category,
                "monthly_trends": monthly_trends,
                "top_merchants": top_merchants,
                "unusual_transactions": unusual_transactions,
                "unusual_threshold": unusual_threshold,
                "available_months": available_months,
                "selected_month": selected_month,
                "budget_status": budget_status,
            }
        )
    finally:
        conn.close()
