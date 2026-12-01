"""
export_routes.py - Export financial reports and filtered transactions as CSV or PDF.
"""

import io
import os
from datetime import datetime
import pandas as pd
from flask import Blueprint, Response, request, send_file
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from backend.auth import get_current_user_id, login_required
from backend.config import CATEGORIES
from backend.database import get_db_connection

export_bp = Blueprint("export", __name__, url_prefix="/api/export")


def _fetch_filtered_transactions(conn, user_id: int):
    """Fetch user transactions respecting optional query filters."""
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    txn_type = request.args.get("txn_type", "").strip()
    month = request.args.get("month", "").strip()
    unusual_only = request.args.get("unusual_only", "").strip().lower() == "true"

    query = """
        SELECT txn_date, description, merchant, txn_type, amount, category, payment_mode, is_unusual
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

    query += " ORDER BY txn_date DESC, id DESC"
    return [dict(r) for r in conn.execute(query, params).fetchall()]


def _safe_text(text: str, unicode_font: bool) -> str:
    """Keep text safe for built-in PDF fonts when no TTF Unicode font is loaded."""
    if unicode_font:
        return str(text)
    cleaned = str(text).replace("₹", "INR ")
    return cleaned.encode("latin-1", "replace").decode("latin-1")


def _fmt_inr(value: float, unicode_font: bool) -> str:
    prefix = "₹" if unicode_font else "INR "
    return f"{prefix}{value:,.2f}"


@export_bp.route("/csv", methods=["GET"])
@login_required
def export_csv():
    """Export the user's transactions (filtered if query params provided) as a CSV file."""
    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        rows = _fetch_filtered_transactions(conn, user_id)
    finally:
        conn.close()

    if rows:
        df = pd.DataFrame(rows)
        df["is_unusual"] = df["is_unusual"].map({1: "Yes", 0: "No"})
        df = df.rename(
            columns={
                "txn_date": "Date",
                "description": "Description",
                "merchant": "Merchant",
                "txn_type": "Type",
                "amount": "Amount (INR)",
                "category": "Category",
                "payment_mode": "Payment Mode",
                "is_unusual": "Unusual Transaction",
            }
        )
    else:
        df = pd.DataFrame(
            columns=[
                "Date",
                "Description",
                "Merchant",
                "Type",
                "Amount (INR)",
                "Category",
                "Payment Mode",
                "Unusual Transaction",
            ]
        )

    csv_buffer = io.StringIO()
    df.to_csv(csv_buffer, index=False)
    filename = f"finance_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

    return Response(
        csv_buffer.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@export_bp.route("/pdf", methods=["GET"])
@login_required
def export_pdf():
    """Generate and download a formatted PDF personal finance summary report."""
    user_id = get_current_user_id()
    conn = get_db_connection()
    try:
        user = conn.execute(
            "SELECT full_name, email FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        rows = _fetch_filtered_transactions(conn, user_id)
    finally:
        conn.close()

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Try loading a system TTF font that supports the ₹ symbol cleanly
    unicode_font = False
    for font_path in (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if os.path.exists(font_path):
            try:
                pdf.add_font("CustomSans", "", font_path)
                pdf.add_font("CustomSans", "B", font_path)
                unicode_font = True
                break
            except Exception:
                unicode_font = False

    font_family = "CustomSans" if unicode_font else "Helvetica"

    # Header
    pdf.set_font(font_family, "B", 18)
    pdf.set_text_color(30, 41, 59)
    pdf.cell(
        0,
        10,
        _safe_text("Personal Finance Dashboard Report", unicode_font),
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )

    pdf.set_font(font_family, "", 10)
    pdf.set_text_color(100, 116, 139)
    owner_name = user["full_name"] if user else "User"
    month_label = request.args.get("month", "").strip() or "All Months"
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    pdf.cell(
        0,
        6,
        _safe_text(
            f"Account: {owner_name} | Period: {month_label} | Generated: {generated_at}",
            unicode_font,
        ),
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.ln(4)

    # Calculate totals
    income = sum(r["amount"] for r in rows if r["txn_type"] == "Credit")
    expenses = sum(r["amount"] for r in rows if r["txn_type"] == "Debit")
    savings = income - expenses

    # Summary Section
    pdf.set_font(font_family, "B", 13)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 8, "Financial Summary", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_font(font_family, "", 11)
    pdf.cell(62, 8, _safe_text(f"Total Income: {_fmt_inr(income, unicode_font)}", unicode_font), border=1)
    pdf.cell(62, 8, _safe_text(f"Total Expenses: {_fmt_inr(expenses, unicode_font)}", unicode_font), border=1)
    pdf.cell(
        66,
        8,
        _safe_text(f"Net Savings: {_fmt_inr(savings, unicode_font)}", unicode_font),
        border=1,
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.ln(5)

    # Spending by Category
    pdf.set_font(font_family, "B", 13)
    pdf.cell(0, 8, "Spending by Category", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(font_family, "", 10)
    cat_totals = {c: 0.0 for c in CATEGORIES}
    for r in rows:
        if r["txn_type"] == "Debit":
            cat_totals[r["category"]] = cat_totals.get(r["category"], 0.0) + float(r["amount"])

    for cat in CATEGORIES:
        pdf.cell(70, 7, _safe_text(cat, unicode_font), border=1)
        pdf.cell(
            50,
            7,
            _safe_text(_fmt_inr(cat_totals[cat], unicode_font), unicode_font),
            border=1,
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
    pdf.ln(5)

    # Unusual Transactions
    unusual = [r for r in rows if r["is_unusual"] == 1]
    if unusual:
        pdf.set_font(font_family, "B", 13)
        pdf.set_text_color(185, 28, 28)
        pdf.cell(
            0,
            8,
            f"Unusually Large Transactions ({len(unusual)})",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.set_text_color(15, 23, 42)
        pdf.set_font(font_family, "", 9)
        for r in unusual[:10]:
            line = f"{r['txn_date']} | {r['merchant']} | {r['category']} | {_fmt_inr(r['amount'], unicode_font)}"
            pdf.cell(0, 6, _safe_text(line, unicode_font), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(4)

    # Transaction Table (up to 60 recent rows to keep PDF crisp)
    pdf.set_font(font_family, "B", 13)
    pdf.cell(
        0,
        8,
        f"Transactions ({min(len(rows), 60)} of {len(rows)})",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )

    pdf.set_font(font_family, "B", 9)
    pdf.set_fill_color(241, 245, 249)
    col_widths = [24, 48, 30, 22, 32, 34]
    headers = ["Date", "Merchant", "Category", "Type", "Mode", "Amount"]
    for w, h in zip(col_widths, headers):
        pdf.cell(w, 7, h, border=1, fill=True)
    pdf.ln()

    pdf.set_font(font_family, "", 8.5)
    for r in rows[:60]:
        pdf.cell(col_widths[0], 6.5, _safe_text(r["txn_date"], unicode_font), border=1)
        pdf.cell(col_widths[1], 6.5, _safe_text(r["merchant"][:24], unicode_font), border=1)
        pdf.cell(col_widths[2], 6.5, _safe_text(r["category"], unicode_font), border=1)
        pdf.cell(col_widths[3], 6.5, _safe_text(r["txn_type"], unicode_font), border=1)
        pdf.cell(col_widths[4], 6.5, _safe_text(r["payment_mode"][:16], unicode_font), border=1)
        pdf.cell(
            col_widths[5],
            6.5,
            _safe_text(_fmt_inr(r["amount"], unicode_font), unicode_font),
            border=1,
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

    pdf_bytes = bytes(pdf.output())
    filename = f"finance_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"

    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )
