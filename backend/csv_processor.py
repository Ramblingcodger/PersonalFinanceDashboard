"""
csv_processor.py - Pandas-powered CSV validation, cleaning, auto-categorisation,
merchant extraction, and unusual transaction detection.
"""

import io
import re
from datetime import datetime
import pandas as pd
from backend.config import CATEGORIES


# Keyword rules used to automatically assign one of the 7 required categories
CATEGORY_KEYWORDS = {
    "Food": [
        "swiggy", "zomato", "bigbasket", "blinkit", "zepto", "instamart",
        "dominos", "pizza", "starbucks", "cafe", "coffee", "restaurant",
        "bakery", "kfc", "mcdonald", "burger", "food", "grocery", "groceries",
        "dunzo", "eatfit", "chai", "dining", "biryani", "sweet", "milk"
    ],
    "Travel": [
        "uber", "ola", "rapido", "irctc", "indigo", "air india", "spicejet",
        "vistara", "akasa", "makemytrip", "goibibo", "redbus", "metro",
        "fuel", "petrol", "diesel", "hpcl", "iocl", "bpcl", "fastag",
        "flight", "rail", "cab", "train", "travel", "airline", "airport", "toll"
    ],
    "Shopping": [
        "amazon", "flipkart", "myntra", "ajio", "nykaa", "meesho", "croma",
        "reliance digital", "apple store", "decathlon", "ikea", "retail",
        "fashion", "electronics", "store", "mall", "mart", "dmart", "tata cliq",
        "zudio", "westside", "smartwatch", "shopping"
    ],
    "Bills": [
        "airtel", "jio", "jiofiber", "vodafone", "vi ", "bescom", "tata power",
        "adani", "electricity", "broadband", "wifi", "postpaid", "prepaid",
        "recharge", "gas", "water", "rent", "maintenance", "insurance", "lic",
        "emi", "bill", "utility", "dth", "tata play"
    ],
    "Education": [
        "udemy", "coursera", "edx", "unacademy", "byju", "upgrad", "school",
        "college", "university", "tuition", "book", "bookstore", "exam",
        "fee", "course", "oxford", "certification", "academy", "skillshare"
    ],
    "Entertainment": [
        "netflix", "spotify", "prime video", "hotstar", "disney", "bookmyshow",
        "pvr", "inox", "cinema", "movie", "gaming", "steam", "playstation",
        "xbox", "youtube", "concert", "theatre", "sony liv", "zee5"
    ],
}


def categorise_transaction(description: str, txn_type: str = "Debit") -> str:
    """
    Automatically assign a transaction to one of:
    Food, Travel, Shopping, Bills, Education, Entertainment, or Other.
    """
    if not description:
        return "Other"

    text = f" {description.lower()} "
    if txn_type == "Credit":
        return "Other"

    for category, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if kw in text:
                return category
    return "Other"


def extract_merchant(description: str) -> str:
    """
    Extract a clean, readable merchant name from bank or UPI narration strings.
    Examples:
      'UPI/SWIGGY/order101@okicici' -> 'Swiggy'
      'Salary Credit - TechCorp India Pvt Ltd' -> 'TechCorp India Pvt Ltd'
    """
    if not description:
        return "Unknown"

    raw = description.strip()

    # Handle slash-separated UPI formats like UPI/MERCHANT/note@bank
    if "/" in raw:
        parts = [p.strip() for p in raw.split("/") if p.strip()]
        # Skip leading UPI/IMPS/NEFT tokens and VPA handles containing '@'
        filtered = [
            p for p in parts
            if p.upper() not in {"UPI", "IMPS", "NEFT", "RTGS", "POS", "ATM"}
            and "@" not in p
            and not p.isdigit()
        ]
        if filtered:
            return _clean_merchant_label(filtered[0])

    # Handle hyphenated descriptions like "CROMA ELECTRONICS - SMARTWATCH"
    if " - " in raw:
        left, right = [s.strip() for s in raw.split(" - ", 1)]
        if left.lower().startswith("salary"):
            return _clean_merchant_label(right)
        return _clean_merchant_label(left)

    return _clean_merchant_label(raw)


def _clean_merchant_label(label: str) -> str:
    """Normalize merchant text spacing and capitalization."""
    cleaned = re.sub(r"\s+", " ", label).strip()
    # Keep mixed-case names readable, convert ALL CAPS or all lowercase to Title Case
    if cleaned.isupper() or cleaned.islower():
        cleaned = cleaned.title()
    return cleaned[:60] if cleaned else "Unknown"


def _find_column(columns_map: dict, candidates: list):
    """Find the first matching column name (case-insensitive) from a list of candidates."""
    for candidate in candidates:
        if candidate in columns_map:
            return columns_map[candidate]
    return None


def _clean_amount(value) -> float:
    """Convert raw currency strings like '₹1,250.50' or 'INR 500' to float, or NaN."""
    if pd.isna(value):
        return float("nan")
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null", "-", "--"}:
        return float("nan")
    # Remove currency symbols, commas, and spaces
    text = re.sub(r"[₹$,\s]", "", text)
    text = re.sub(r"^(INR|RS\.?)", "", text, flags=re.IGNORECASE).strip()
    try:
        return float(text)
    except ValueError:
        return float("nan")


def parse_and_clean_csv(file_bytes: bytes) -> tuple[list[dict], dict]:
    """
    Read, validate, and clean an uploaded bank or UPI CSV statement using Pandas.

    Returns:
        (cleaned_transactions, summary_stats)
    Raises:
        ValueError with a beginner-friendly message if validation fails.
    """
    if not file_bytes or not file_bytes.strip():
        raise ValueError("The uploaded CSV file is empty.")

    # Decode file safely (UTF-8 with BOM support, fallback to latin-1)
    text_data = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text_data = file_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text_data is None:
        raise ValueError("Could not read file text. Please upload a valid UTF-8 CSV file.")

    try:
        df = pd.read_csv(io.StringIO(text_data))
    except Exception as exc:
        raise ValueError(f"Invalid CSV format: {exc}") from exc

    if df.empty:
        raise ValueError("The CSV file contains headers but no transaction rows.")

    # Drop completely blank rows and normalize column names
    df = df.dropna(how="all").copy()
    df.columns = [str(col).strip() for col in df.columns]
    col_map = {col.lower().replace(" ", "_"): col for col in df.columns}
    # Also map without underscores for flexible matching
    for col in df.columns:
        col_map.setdefault(col.lower(), col)

    date_col = _find_column(
        col_map,
        ["date", "txn_date", "transaction_date", "value_date", "posting_date"],
    )
    desc_col = _find_column(
        col_map,
        ["description", "narration", "particulars", "remarks", "details", "merchant"],
    )
    amount_col = _find_column(col_map, ["amount", "txn_amount", "transaction_amount"])
    type_col = _find_column(col_map, ["type", "txn_type", "transaction_type", "dr_cr", "drcr"])
    debit_col = _find_column(col_map, ["debit", "withdrawal", "withdrawal_amt", "dr"])
    credit_col = _find_column(col_map, ["credit", "deposit", "deposit_amt", "cr"])
    mode_col = _find_column(col_map, ["payment_mode", "mode", "channel", "method"])
    cat_col = _find_column(col_map, ["category"])

    missing_parts = []
    if not date_col:
        missing_parts.append("Date")
    if not desc_col:
        missing_parts.append("Description / Narration")
    if not amount_col and not (debit_col or credit_col):
        missing_parts.append("Amount (or Debit/Credit columns)")

    if missing_parts:
        raise ValueError(
            "CSV is missing required columns: "
            + ", ".join(missing_parts)
            + ". Expected headers like Date, Description, Type, Amount."
        )

    total_rows = len(df)
    cleaned_records = []
    skipped_rows = 0

    for _, row in df.iterrows():
        raw_date = row.get(date_col)
        raw_desc = row.get(desc_col)

        if pd.isna(raw_date) or pd.isna(raw_desc):
            skipped_rows += 1
            continue

        desc_str = re.sub(r"\s+", " ", str(raw_desc)).strip()
        if not desc_str:
            skipped_rows += 1
            continue

        # Parse date flexibly: ISO YYYY-MM-DD stays year-first; Indian bank formats use DD-MM-YYYY
        date_text = str(raw_date).strip()
        is_year_first = bool(re.match(r"^\d{4}[-/]", date_text))
        parsed_date = pd.to_datetime(
            date_text,
            errors="coerce",
            format="mixed",
            dayfirst=not is_year_first,
        )
        if pd.isna(parsed_date):
            skipped_rows += 1
            continue

        # Determine transaction type and positive amount
        txn_type = None
        amount = float("nan")

        if amount_col:
            amount = _clean_amount(row.get(amount_col))
            if pd.isna(amount):
                skipped_rows += 1
                continue

            if type_col and not pd.isna(row.get(type_col)):
                raw_type = str(row.get(type_col)).strip().lower()
                if raw_type in {"credit", "cr", "c", "income", "deposit"}:
                    txn_type = "Credit"
                elif raw_type in {"debit", "dr", "d", "expense", "withdrawal"}:
                    txn_type = "Debit"
                else:
                    skipped_rows += 1
                    continue
            else:
                # Infer from sign if Type column is omitted
                if amount < 0:
                    txn_type = "Debit"
                    amount = abs(amount)
                else:
                    txn_type = "Credit" if "salary" in desc_str.lower() or "refund" in desc_str.lower() else "Debit"
        else:
            debit_val = _clean_amount(row.get(debit_col)) if debit_col else float("nan")
            credit_val = _clean_amount(row.get(credit_col)) if credit_col else float("nan")
            if not pd.isna(credit_val) and credit_val > 0:
                txn_type = "Credit"
                amount = credit_val
            elif not pd.isna(debit_val) and debit_val > 0:
                txn_type = "Debit"
                amount = debit_val
            else:
                skipped_rows += 1
                continue

        if pd.isna(amount) or amount <= 0:
            skipped_rows += 1
            continue

        amount = round(abs(float(amount)), 2)

        # Payment mode cleaning
        payment_mode = "UPI"
        if mode_col and not pd.isna(row.get(mode_col)):
            mode_val = str(row.get(mode_col)).strip()
            if mode_val:
                payment_mode = mode_val[:30]
        elif "upi" in desc_str.lower():
            payment_mode = "UPI"
        elif any(tag in desc_str.lower() for tag in ("neft", "imps", "rtgs")):
            payment_mode = "NetBanking"

        # Respect valid provided category or auto-categorise
        category = None
        if cat_col and not pd.isna(row.get(cat_col)):
            provided_cat = str(row.get(cat_col)).strip().title()
            if provided_cat in CATEGORIES:
                category = provided_cat
        if not category:
            category = categorise_transaction(desc_str, txn_type)

        cleaned_records.append(
            {
                "txn_date": parsed_date.strftime("%Y-%m-%d"),
                "description": desc_str[:255],
                "merchant": extract_merchant(desc_str),
                "txn_type": txn_type,
                "amount": amount,
                "category": category,
                "payment_mode": payment_mode,
            }
        )

    if not cleaned_records:
        raise ValueError(
            "No valid transactions found after cleaning. "
            "Check that dates, descriptions, and positive amounts are properly formatted."
        )

    summary = {
        "total_rows": total_rows,
        "imported_rows": len(cleaned_records),
        "skipped_rows": skipped_rows,
    }
    return cleaned_records, summary


def compute_unusual_threshold(debit_amounts: list[float]) -> float | None:
    """
    Compute a robust threshold for unusually large Debit transactions using Pandas.
    Uses Q3 + 3 * IQR (and at least 4x median) so extreme outliers don't hide other outliers.
    Returns None if there are fewer than 4 debit transactions.
    """
    if len(debit_amounts) < 4:
        return None

    series = pd.Series(debit_amounts, dtype="float64")
    q1 = float(series.quantile(0.25))
    median = float(series.quantile(0.50))
    q3 = float(series.quantile(0.75))
    iqr = q3 - q1

    if iqr > 0:
        threshold = max(q3 + 3.0 * iqr, median * 4.0, 5000.0)
    else:
        threshold = max(median * 3.0, 2000.0)

    return round(threshold, 2)


def refresh_unusual_flags(conn, user_id: int) -> float | None:
    """
    Recalculate `is_unusual` flags for all of a user's Debit transactions in SQLite.
    Credits are never flagged as unusual spending.
    """
    rows = conn.execute(
        "SELECT id, txn_type, amount FROM transactions WHERE user_id = ?",
        (user_id,),
    ).fetchall()

    debit_rows = [r for r in rows if r["txn_type"] == "Debit"]
    threshold = compute_unusual_threshold([float(r["amount"]) for r in debit_rows])

    # Reset all flags first
    conn.execute("UPDATE transactions SET is_unusual = 0 WHERE user_id = ?", (user_id,))

    if threshold is not None:
        unusual_ids = [r["id"] for r in debit_rows if float(r["amount"]) >= threshold]
        if unusual_ids:
            placeholders = ",".join("?" for _ in unusual_ids)
            conn.execute(
                f"UPDATE transactions SET is_unusual = 1 WHERE user_id = ? AND id IN ({placeholders})",
                [user_id, *unusual_ids],
            )

    conn.commit()
    return threshold


def parse_payment_sms(sms_text: str) -> dict:
    """
    Parse a raw Indian bank or UPI SMS/notification alert into a structured transaction.

    Examples:
      "Rs. 485.50 debited from A/c **4521 on 05-12-2026 to VPA swiggy@okicici (UPI Ref 123)."
      "INR 2,499.00 spent on HDFC Card xx8812 at AMAZON PAY INDIA on 05-12-2026."
      "Your A/c is credited with Rs 18,000.00 on 05-12-2026 from TECHCORP INDIA via NEFT."
    """
    raw = re.sub(r"\s+", " ", (sms_text or "")).strip()
    if len(raw) < 8:
        raise ValueError("Please paste a bank or UPI SMS notification message.")

    lower = raw.lower()

    # 1. Extract amount (requires currency indicator like Rs, INR, or ₹)
    amt_match = re.search(
        r"(?:rs\.?|inr|₹)\s*([0-9,]+(?:\.\d{1,2})?)",
        raw,
        flags=re.IGNORECASE,
    )
    if not amt_match:
        raise ValueError(
            "Could not find a rupee amount (e.g. Rs. 450, INR 1,200, or ₹500) in the message."
        )

    amount = round(float(amt_match.group(1).replace(",", "")), 2)
    if amount <= 0:
        raise ValueError("Transaction amount in the SMS must be greater than ₹0.")

    # 2. Detect transaction type (Credit vs Debit)
    credit_words = ("credited", "received", "deposited", "refund", "cashback")
    debit_words = ("debited", "spent", "paid", "withdrawn", "sent", "deducted", "purchase")
    if any(w in lower for w in credit_words):
        txn_type = "Credit"
    elif any(w in lower for w in debit_words):
        txn_type = "Debit"
    else:
        raise ValueError(
            "Could not tell whether this is a Debit or Credit (expected words like 'debited', 'spent', 'paid', or 'credited')."
        )

    # 3. Detect payment mode
    if "upi" in lower or "vpa" in lower or "@" in raw:
        payment_mode = "UPI"
    elif any(tag in lower for tag in ("neft", "imps", "rtgs", "netbanking")):
        payment_mode = "NetBanking"
    elif "card" in lower:
        payment_mode = "Card"
    else:
        payment_mode = "UPI"

    # 4. Extract date (or default to today)
    txn_date = datetime.now().strftime("%Y-%m-%d")
    date_match = re.search(r"\b(\d{4}-\d{2}-\d{2}|\d{2}[-/]\d{2}[-/]\d{4})\b", raw)
    if date_match:
        date_str = date_match.group(1)
        is_year_first = bool(re.match(r"^\d{4}-", date_str))
        parsed_dt = pd.to_datetime(date_str, errors="coerce", dayfirst=not is_year_first)
        if not pd.isna(parsed_dt):
            txn_date = parsed_dt.strftime("%Y-%m-%d")

    # 5. Extract merchant name from VPA or 'at/to/from <Merchant>'
    merchant = None
    vpa_match = re.search(r"\b([a-zA-Z0-9._-]+)@[a-zA-Z0-9.-]+\b", raw)
    if vpa_match:
        vpa_handle = re.sub(r"[._-]+", " ", vpa_match.group(1))
        merchant = _clean_merchant_label(vpa_handle)

    if not merchant:
        phrase_match = re.search(
            r"\b(?:at|to|from)\s+(?:vpa\s+)?([A-Za-z0-9 &._-]{2,50}?)(?=\s+(?:on|via|for|ref|upi|using)\b|[.(,]|$)",
            raw,
            flags=re.IGNORECASE,
        )
        if phrase_match:
            candidate = phrase_match.group(1).strip()
            if candidate.lower() not in {"a/c", "account", "your", "bank"}:
                merchant = _clean_merchant_label(candidate)

    if not merchant:
        merchant = "Online Transfer" if txn_type == "Credit" else "Online Merchant"

    category = categorise_transaction(f"{merchant} {raw}", txn_type)

    return {
        "txn_date": txn_date,
        "description": raw[:255],
        "merchant": merchant,
        "txn_type": txn_type,
        "amount": amount,
        "category": category,
        "payment_mode": payment_mode,
    }
