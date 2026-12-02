"""ARA - Intelligent Personal Finance and Subscription Management Platform."""

import csv
from datetime import datetime, timedelta
from functools import wraps
import io
import os
import sqlite3
from flask import Flask, Response, jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from finance_engine import (
    ALL_CATEGORIES,
    analyze_subscription_savings,
    build_monthly_summary,
    categorize_description,
    compare_budgets,
    detect_anomalies,
    detect_recurring_transactions,
    month_key,
    normalize_category,
    parse_date,
    subscription_monthly_cost,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATABASE = os.environ.get("ARA_DB_PATH", os.path.join(BASE_DIR, "expenses.db"))

app = Flask(__name__)
app.config["DATABASE"] = DEFAULT_DATABASE
app.secret_key = os.environ.get("ARA_SECRET_KEY", "ara-personal-finance-secret-key")
_initialized_dbs: set[str] = set()


def get_db():
    """Open a SQLite connection configured with dict-like Row access."""
    db_path = app.config.get("DATABASE", DEFAULT_DATABASE)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


@app.before_request
def _ensure_db_initialized():
    db_path = app.config.get("DATABASE", DEFAULT_DATABASE)
    if db_path not in _initialized_dbs:
        init_db(db_path)


def _table_columns(conn, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def init_db(db_path: str | None = None):
    """Create and safely migrate all required SQLite tables."""
    if db_path is not None:
        app.config["DATABASE"] = db_path
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            full_name TEXT DEFAULT '',
            monthly_income REAL DEFAULT 0,
            savings_goal REAL DEFAULT 0,
            currency TEXT DEFAULT '₹',
            created_at TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount REAL NOT NULL,
            category TEXT NOT NULL,
            description TEXT DEFAULT '',
            merchant TEXT DEFAULT '',
            payment_method TEXT DEFAULT 'UPI',
            date TEXT NOT NULL,
            is_recurring INTEGER DEFAULT 0,
            source TEXT DEFAULT 'manual',
            created_at TEXT DEFAULT ''
        )
    """)

    # Migrate legacy prototype expenses table if needed
    existing_exp_cols = _table_columns(conn, "expenses")
    migrations = [
        ("user_id", "INTEGER"),
        ("merchant", "TEXT DEFAULT ''"),
        ("payment_method", "TEXT DEFAULT 'UPI'"),
        ("is_recurring", "INTEGER DEFAULT 0"),
        ("source", "TEXT DEFAULT 'manual'"),
        ("created_at", "TEXT DEFAULT ''"),
    ]
    for col_name, col_def in migrations:
        if col_name not in existing_exp_cols:
            conn.execute(f"ALTER TABLE expenses ADD COLUMN {col_name} {col_def}")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category TEXT NOT NULL DEFAULT 'ALL',
            amount REAL NOT NULL,
            month TEXT NOT NULL DEFAULT 'ALL',
            updated_at TEXT NOT NULL,
            UNIQUE(user_id, category, month)
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            amount REAL NOT NULL,
            billing_cycle TEXT NOT NULL DEFAULT 'monthly',
            category TEXT NOT NULL DEFAULT 'Entertainment',
            next_billing_date TEXT DEFAULT '',
            last_used_date TEXT DEFAULT '',
            usage_frequency TEXT NOT NULL DEFAULT 'medium',
            status TEXT NOT NULL DEFAULT 'active',
            auto_detected INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            alert_type TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'ALL',
            severity TEXT NOT NULL DEFAULT 'warning',
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            month TEXT NOT NULL,
            is_read INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)

    # Keep legacy table untouched if present so nothing breaks
    conn.execute("""
        CREATE TABLE IF NOT EXISTS budget (
            id INTEGER PRIMARY KEY,
            amount REAL NOT NULL
        )
    """)

    conn.commit()
    conn.close()
    _initialized_dbs.add(app.config.get("DATABASE", DEFAULT_DATABASE))


def _serialize_user(row) -> dict | None:
    if not row:
        return None
    return {
        "id": row["id"],
        "username": row["username"],
        "email": row["email"],
        "full_name": row["full_name"] or row["username"],
        "monthly_income": float(row["monthly_income"] or 0),
        "savings_goal": float(row["savings_goal"] or 0),
        "currency": row["currency"] or "₹",
        "created_at": row["created_at"],
    }


def get_current_user(conn) -> dict | None:
    """Return the logged-in user dict or None."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return _serialize_user(row)


def login_required(fn):
    """Decorator enforcing authenticated user session on API endpoints."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"message": "Authentication required. Please log in."}), 401
        return fn(*args, **kwargs)
    return wrapper


def _fetch_user_transactions(conn, user_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM expenses WHERE user_id = ? ORDER BY date DESC, id DESC",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _fetch_user_budgets(conn, user_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM budgets WHERE user_id = ?",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _fetch_user_subscriptions(conn, user_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM subscriptions WHERE user_id = ? ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    subs = []
    for r in rows:
        item = dict(r)
        item["monthly_cost"] = subscription_monthly_cost(
            item["amount"], item.get("billing_cycle", "monthly")
        )
        item["annual_cost"] = round(item["monthly_cost"] * 12, 2)
        subs.append(item)
    return subs


def _upsert_alert(
    conn,
    user_id: int,
    alert_type: str,
    category: str,
    severity: str,
    title: str,
    message: str,
    month: str,
) -> dict | None:
    """Insert or update an alert for (user_id, alert_type, category, month) without duplicating."""
    existing = conn.execute(
        """
        SELECT id, is_read FROM alerts
        WHERE user_id = ? AND alert_type = ? AND category = ? AND month = ?
        ORDER BY id DESC LIMIT 1
        """,
        (user_id, alert_type, category, month),
    ).fetchone()

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if existing:
        conn.execute(
            """
            UPDATE alerts
            SET severity = ?, title = ?, message = ?, created_at = ?
            WHERE id = ?
            """,
            (severity, title, message, now_str, existing["id"]),
        )
        row = conn.execute("SELECT * FROM alerts WHERE id = ?", (existing["id"],)).fetchone()
        return dict(row)

    cur = conn.execute(
        """
        INSERT INTO alerts (user_id, alert_type, category, severity, title, message, month, is_read, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (user_id, alert_type, category, severity, title, message, month, now_str),
    )
    row = conn.execute("SELECT * FROM alerts WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def evaluate_budget_alerts(conn, user_id: int, target_month: str) -> list[dict]:
    """Compare actual expenses against budgets and generate/update budget alerts."""
    transactions = _fetch_user_transactions(conn, user_id)
    budgets = _fetch_user_budgets(conn, user_id)
    comparison = compare_budgets(budgets, transactions, target_month)

    triggered = []
    checks = [comparison["overall"]] + comparison["categories"]

    for item in checks:
        cat = item["category"]
        label = "Monthly Overall" if cat == "ALL" else cat
        if item["status"] == "exceeded":
            over_by = round(item["actual"] - item["limit"], 2)
            alert = _upsert_alert(
                conn,
                user_id,
                "budget_exceeded",
                cat,
                "danger",
                f"Budget Exceeded: {label}",
                (
                    f"{label} spending in {target_month} reached ₹{item['actual']:.2f}, "
                    f"exceeding your ₹{item['limit']:.2f} limit by ₹{over_by:.2f} "
                    f"({item['utilization_pct']}% used)."
                ),
                target_month,
            )
            if alert:
                triggered.append(alert)
        elif item["status"] == "near_limit":
            alert = _upsert_alert(
                conn,
                user_id,
                "budget_warning",
                cat,
                "warning",
                f"Approaching Budget Limit: {label}",
                (
                    f"{label} spending in {target_month} is at ₹{item['actual']:.2f} "
                    f"({item['utilization_pct']}% of your ₹{item['limit']:.2f} limit)."
                ),
                target_month,
            )
            if alert:
                triggered.append(alert)

    return triggered


def _evaluate_transaction_anomaly_alert(conn, user_id: int, tx_id: int, target_month: str):
    """Create an alert if the newly added transaction is flagged as an unusual outlier."""
    transactions = _fetch_user_transactions(conn, user_id)
    anomalies = detect_anomalies(transactions, target_month)
    for anom in anomalies:
        if anom.get("transaction_id") == tx_id:
            _upsert_alert(
                conn,
                user_id,
                f"anomaly_{anom['type']}",
                anom["category"],
                "danger" if anom["severity"] == "high" else "warning",
                anom["title"],
                anom["description"],
                target_month,
            )


def _compute_prediction(transactions: list[dict], budgets: list[dict], month: str) -> dict:
    """Calculate projected month-end spend vs overall monthly budget."""
    month_txs = [t for t in transactions if month_key(t["date"]) == month]
    spent = round(sum(float(t["amount"]) for t in month_txs), 2)

    year, mon = map(int, month.split("-"))
    if mon == 12:
        next_month_dt = datetime(year + 1, 1, 1)
    else:
        next_month_dt = datetime(year, mon + 1, 1)
    days_in_month = (next_month_dt - datetime(year, mon, 1)).days

    now = datetime.now()
    if month == now.strftime("%Y-%m"):
        days_passed = max(now.day, 1)
        days_remaining = max(days_in_month - days_passed, 0)
    else:
        days_passed = days_in_month
        days_remaining = 0

    avg_daily = round(spent / days_passed, 2) if days_passed > 0 else 0.0
    predicted = round(avg_daily * days_in_month, 2)

    comp = compare_budgets(budgets, transactions, month)
    budget_amt = comp["overall"]["limit"]
    diff = round(predicted - budget_amt, 2)

    if budget_amt <= 0:
        status = "no_budget"
        recommendation = "Set a monthly budget to unlock month-end spend projections."
    elif predicted > budget_amt:
        status = "danger"
        recommendation = (
            f"Projected spending for {month} is ₹{predicted:.2f}, which may exceed your "
            f"₹{budget_amt:.2f} budget by ₹{diff:.2f}."
        )
    else:
        status = "safe"
        recommendation = (
            f"Projected spending for {month} is ₹{predicted:.2f}, staying within your "
            f"₹{budget_amt:.2f} budget."
        )

    return {
        "month": month,
        "spent": spent,
        "days_passed": days_passed,
        "days_remaining": days_remaining,
        "days_in_month": days_in_month,
        "average_daily": avg_daily,
        "predicted_spending": predicted,
        "budget": budget_amt,
        "difference": diff,
        "status": status,
        "recommendation": recommendation,
    }


# =========================================================
# HOME PAGE
# =========================================================

@app.route("/")
def home():
    return render_template("index.html")


# =========================================================
# 1. USER REGISTRATION & FINANCIAL PROFILE
# =========================================================

@app.route("/api/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    full_name = (data.get("full_name") or username).strip()

    try:
        monthly_income = float(data.get("monthly_income") or 0)
        savings_goal = float(data.get("savings_goal") or 0)
    except (TypeError, ValueError):
        return jsonify({"message": "Monthly income and savings goal must be numeric."}), 400

    currency = (data.get("currency") or "₹").strip() or "₹"

    if not username or not email or len(password) < 4:
        return jsonify({
            "message": "Username, valid email, and password (at least 4 characters) are required."
        }), 400
    if monthly_income < 0 or savings_goal < 0:
        return jsonify({"message": "Income and savings goal cannot be negative."}), 400

    conn = get_db()
    existing = conn.execute(
        "SELECT id FROM users WHERE LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?)",
        (username, email),
    ).fetchone()
    if existing:
        conn.close()
        return jsonify({"message": "Username or email is already registered."}), 409

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur = conn.execute(
        """
        INSERT INTO users (username, email, password_hash, full_name, monthly_income, savings_goal, currency, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            username,
            email,
            generate_password_hash(password),
            full_name,
            monthly_income,
            savings_goal,
            currency,
            now_str,
        ),
    )
    user_id = cur.lastrowid
    conn.commit()
    user_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()

    session["user_id"] = user_id
    return jsonify({
        "message": "Account registered successfully!",
        "user": _serialize_user(user_row),
    }), 201


@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    identifier = (data.get("username") or data.get("email") or "").strip()
    password = data.get("password") or ""

    if not identifier or not password:
        return jsonify({"message": "Username/email and password are required."}), 400

    conn = get_db()
    user_row = conn.execute(
        "SELECT * FROM users WHERE LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?)",
        (identifier, identifier),
    ).fetchone()
    conn.close()

    if not user_row or not check_password_hash(user_row["password_hash"], password):
        return jsonify({"message": "Invalid username/email or password."}), 401

    session["user_id"] = user_row["id"]
    return jsonify({
        "message": "Logged in successfully!",
        "user": _serialize_user(user_row),
    })


@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.pop("user_id", None)
    return jsonify({"message": "Logged out successfully."})


@app.route("/api/me", methods=["GET"])
def api_me():
    conn = get_db()
    user = get_current_user(conn)
    conn.close()
    return jsonify({"user": user})


@app.route("/api/profile", methods=["PUT"])
@login_required
def api_update_profile():
    data = request.get_json(silent=True) or {}
    user_id = session["user_id"]

    conn = get_db()
    current = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not current:
        conn.close()
        return jsonify({"message": "User not found."}), 404

    full_name = (data.get("full_name") if data.get("full_name") is not None else current["full_name"]).strip()
    email = (data.get("email") if data.get("email") is not None else current["email"]).strip().lower()
    currency = (data.get("currency") if data.get("currency") is not None else current["currency"]).strip() or "₹"

    try:
        monthly_income = float(
            data["monthly_income"] if data.get("monthly_income") is not None else current["monthly_income"]
        )
        savings_goal = float(
            data["savings_goal"] if data.get("savings_goal") is not None else current["savings_goal"]
        )
    except (TypeError, ValueError):
        conn.close()
        return jsonify({"message": "Monthly income and savings goal must be valid numbers."}), 400

    if monthly_income < 0 or savings_goal < 0:
        conn.close()
        return jsonify({"message": "Income and savings goal cannot be negative."}), 400

    dup = conn.execute(
        "SELECT id FROM users WHERE LOWER(email) = LOWER(?) AND id != ?",
        (email, user_id),
    ).fetchone()
    if dup:
        conn.close()
        return jsonify({"message": "Email is already in use by another account."}), 409

    conn.execute(
        """
        UPDATE users
        SET full_name = ?, email = ?, monthly_income = ?, savings_goal = ?, currency = ?
        WHERE id = ?
        """,
        (full_name, email, monthly_income, savings_goal, currency, user_id),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()

    return jsonify({
        "message": "Financial profile updated successfully!",
        "user": _serialize_user(updated),
    })


# =========================================================
# 2 & 3. TRANSACTIONS (MANUAL, CSV UPLOAD, CATEGORIZATION)
# =========================================================

@app.route("/api/categorize", methods=["POST"])
@app.route("/categorize", methods=["POST"])
def api_categorize():
    data = request.get_json(silent=True) or {}
    description = data.get("description", "")
    return jsonify(categorize_description(description))


@app.route("/api/transactions", methods=["GET"])
@login_required
def api_get_transactions():
    user_id = session["user_id"]
    month = (request.args.get("month") or "").strip()
    category = (request.args.get("category") or "").strip()
    search = (request.args.get("search") or "").strip().lower()

    conn = get_db()
    rows = _fetch_user_transactions(conn, user_id)
    conn.close()

    filtered = []
    for tx in rows:
        if month and month_key(tx["date"]) != month:
            continue
        if category and category.lower() != "all" and normalize_category(tx["category"]).lower() != category.lower():
            continue
        if search:
            haystack = f"{tx.get('description', '')} {tx.get('merchant', '')} {tx.get('category', '')}".lower()
            if search not in haystack:
                continue
        filtered.append(tx)

    return jsonify({"transactions": filtered, "count": len(filtered)})


@app.route("/api/transactions", methods=["POST"])
@login_required
def api_add_transaction():
    user_id = session["user_id"]
    data = request.get_json(silent=True) or {}

    try:
        amount = float(data["amount"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"message": "A valid positive numeric amount is required."}), 400

    if amount <= 0:
        return jsonify({"message": "Amount must be greater than zero."}), 400

    description = (data.get("description") or "").strip()
    merchant = (data.get("merchant") or description).strip()
    payment_method = (data.get("payment_method") or "UPI").strip() or "UPI"
    is_recurring = 1 if data.get("is_recurring") else 0

    raw_category = (data.get("category") or "").strip()
    if not raw_category or raw_category.lower() == "auto":
        category = categorize_description(f"{merchant} {description}")["category"]
    else:
        category = normalize_category(raw_category)

    tx_dt = parse_date(data.get("date"))
    date_str = tx_dt.strftime("%Y-%m-%d %H:%M:%S")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO expenses
        (user_id, amount, category, description, merchant, payment_method, date, is_recurring, source, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'manual', ?)
        """,
        (user_id, amount, category, description, merchant, payment_method, date_str, is_recurring, now_str),
    )
    tx_id = cur.lastrowid

    tx_month = month_key(tx_dt)
    triggered_alerts = evaluate_budget_alerts(conn, user_id, tx_month)
    _evaluate_transaction_anomaly_alert(conn, user_id, tx_id, tx_month)

    conn.commit()
    tx_row = conn.execute("SELECT * FROM expenses WHERE id = ?", (tx_id,)).fetchone()
    conn.close()

    return jsonify({
        "message": "Transaction recorded successfully!",
        "transaction": dict(tx_row),
        "alerts_triggered": triggered_alerts,
    }), 201


@app.route("/api/transactions/<int:tx_id>", methods=["PUT"])
@login_required
def api_edit_transaction(tx_id: int):
    user_id = session["user_id"]
    data = request.get_json(silent=True) or {}

    conn = get_db()
    existing = conn.execute(
        "SELECT * FROM expenses WHERE id = ? AND user_id = ?",
        (tx_id, user_id),
    ).fetchone()
    if not existing:
        conn.close()
        return jsonify({"message": "Transaction not found."}), 404

    try:
        amount = float(data.get("amount", existing["amount"]))
    except (TypeError, ValueError):
        conn.close()
        return jsonify({"message": "Invalid amount."}), 400

    if amount <= 0:
        conn.close()
        return jsonify({"message": "Amount must be greater than zero."}), 400

    description = (data.get("description") if data.get("description") is not None else existing["description"]).strip()
    merchant = (data.get("merchant") if data.get("merchant") is not None else existing["merchant"]).strip()
    payment_method = (data.get("payment_method") if data.get("payment_method") is not None else existing["payment_method"]).strip()
    is_recurring = 1 if data.get("is_recurring", existing["is_recurring"]) else 0

    raw_cat = data.get("category", existing["category"])
    if not raw_cat or str(raw_cat).lower() == "auto":
        category = categorize_description(f"{merchant} {description}")["category"]
    else:
        category = normalize_category(raw_cat)

    date_str = (
        parse_date(data["date"]).strftime("%Y-%m-%d %H:%M:%S")
        if data.get("date")
        else existing["date"]
    )

    conn.execute(
        """
        UPDATE expenses
        SET amount = ?, category = ?, description = ?, merchant = ?, payment_method = ?, date = ?, is_recurring = ?
        WHERE id = ? AND user_id = ?
        """,
        (amount, category, description, merchant, payment_method, date_str, is_recurring, tx_id, user_id),
    )

    evaluate_budget_alerts(conn, user_id, month_key(date_str))
    conn.commit()
    updated = conn.execute("SELECT * FROM expenses WHERE id = ?", (tx_id,)).fetchone()
    conn.close()

    return jsonify({
        "message": "Transaction updated successfully!",
        "transaction": dict(updated),
    })


@app.route("/api/transactions/<int:tx_id>", methods=["DELETE"])
@login_required
def api_delete_transaction(tx_id: int):
    user_id = session["user_id"]
    conn = get_db()
    existing = conn.execute(
        "SELECT id FROM expenses WHERE id = ? AND user_id = ?",
        (tx_id, user_id),
    ).fetchone()
    if not existing:
        conn.close()
        return jsonify({"message": "Transaction not found."}), 404

    conn.execute("DELETE FROM expenses WHERE id = ? AND user_id = ?", (tx_id, user_id))
    conn.commit()
    conn.close()
    return jsonify({"message": "Transaction deleted successfully!"})


@app.route("/api/transactions/upload", methods=["POST"])
@login_required
def api_upload_transactions():
    """Upload transaction records via CSV file or raw CSV text, auto-categorizing missing categories."""
    user_id = session["user_id"]
    csv_text = ""

    if "file" in request.files and request.files["file"].filename:
        raw_bytes = request.files["file"].read()
        try:
            csv_text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            csv_text = raw_bytes.decode("latin-1")
    else:
        payload = request.get_json(silent=True) or {}
        csv_text = payload.get("csv_text", "")

    if not csv_text.strip():
        return jsonify({"message": "Please provide a non-empty CSV file or csv_text."}), 400

    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        return jsonify({"message": "CSV header row is missing."}), 400

    conn = get_db()
    inserted = 0
    skipped = 0
    errors = []
    affected_months = set()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for idx, raw_row in enumerate(reader, start=2):
        row = {str(k).strip().lower(): (v or "").strip() for k, v in raw_row.items() if k is not None}
        amt_raw = row.get("amount") or row.get("debit") or row.get("value") or ""
        desc = row.get("description") or row.get("title") or row.get("narration") or row.get("merchant") or ""
        merchant = row.get("merchant") or desc
        payment_method = row.get("payment_method") or row.get("method") or "Card"
        raw_cat = row.get("category") or ""
        raw_date = row.get("date") or row.get("transaction_date") or ""
        is_rec_raw = (row.get("is_recurring") or row.get("recurring") or "").lower()
        is_recurring = 1 if is_rec_raw in ("1", "true", "yes", "y") else 0

        try:
            clean_amt = amt_raw.replace("₹", "").replace(",", "").strip()
            amount = float(clean_amt)
            if amount <= 0:
                raise ValueError("Amount must be > 0")
        except ValueError:
            skipped += 1
            errors.append(f"Row {idx}: invalid amount '{amt_raw}'")
            continue

        norm_cat = normalize_category(raw_cat) if raw_cat else "Other"
        if not raw_cat or norm_cat == "Other":
            auto_cat = categorize_description(f"{merchant} {desc}")["category"]
            category = auto_cat if auto_cat != "Other" else norm_cat
        else:
            category = norm_cat

        tx_dt = parse_date(raw_date)
        date_str = tx_dt.strftime("%Y-%m-%d %H:%M:%S")
        affected_months.add(month_key(tx_dt))

        conn.execute(
            """
            INSERT INTO expenses
            (user_id, amount, category, description, merchant, payment_method, date, is_recurring, source, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'csv', ?)
            """,
            (user_id, amount, category, desc, merchant, payment_method, date_str, is_recurring, now_str),
        )
        inserted += 1

    alerts_generated = []
    for m in sorted(affected_months):
        alerts_generated.extend(evaluate_budget_alerts(conn, user_id, m))

    conn.commit()
    conn.close()

    return jsonify({
        "message": f"Uploaded {inserted} transactions ({skipped} skipped).",
        "inserted": inserted,
        "skipped": skipped,
        "errors": errors[:10],
        "alerts_generated": alerts_generated,
    }), 201 if inserted > 0 else 400


@app.route("/api/transactions/sample-csv", methods=["GET"])
def api_sample_csv():
    """Download a sample CSV file for testing bulk upload."""
    today = datetime.now()
    m0 = today.strftime("%Y-%m")
    sample = "\n".join([
        "date,description,amount,category,payment_method,is_recurring",
        f"{m0}-02,Swiggy lunch biryani,380,,UPI,0",
        f"{m0}-04,Uber airport cab,640,,UPI,0",
        f"{m0}-05,BESCOM Electricity Bill,1650,,NetBanking,1",
        f"{m0}-06,Netflix Monthly Subscription,649,,Card,1",
        f"{m0}-08,Amazon running shoes,2499,,Card,0",
        f"{m0}-10,JioFiber Broadband Recharge,999,,UPI,1",
        f"{m0}-12,PVR Cinema movie tickets,720,,UPI,0",
        f"{m0}-14,BigBasket weekly groceries,1450,Food,UPI,0",
    ])
    return Response(
        sample,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=ara_sample_transactions.csv"},
    )


# =========================================================
# 4 & 9. RECURRING SUBSCRIPTIONS & SAVINGS RECOMMENDATIONS
# =========================================================

@app.route("/api/subscriptions", methods=["GET"])
@login_required
def api_get_subscriptions():
    user_id = session["user_id"]
    conn = get_db()
    subs = _fetch_user_subscriptions(conn, user_id)
    conn.close()

    active_monthly = round(
        sum(s["monthly_cost"] for s in subs if s.get("status") == "active"), 2
    )
    return jsonify({
        "subscriptions": subs,
        "active_count": sum(1 for s in subs if s.get("status") == "active"),
        "total_monthly_cost": active_monthly,
        "total_annual_cost": round(active_monthly * 12, 2),
    })


@app.route("/api/subscriptions", methods=["POST"])
@login_required
def api_add_subscription():
    user_id = session["user_id"]
    data = request.get_json(silent=True) or {}

    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"message": "Subscription name is required."}), 400

    try:
        amount = float(data["amount"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"message": "Valid subscription amount is required."}), 400
    if amount <= 0:
        return jsonify({"message": "Subscription amount must be greater than zero."}), 400

    billing_cycle = (data.get("billing_cycle") or "monthly").strip().lower()
    if billing_cycle not in ("weekly", "monthly", "quarterly", "yearly", "annual"):
        billing_cycle = "monthly"

    raw_cat = (data.get("category") or "").strip()
    category = normalize_category(raw_cat) if raw_cat else categorize_description(name)["category"]
    usage_frequency = (data.get("usage_frequency") or "medium").strip().lower()
    if usage_frequency not in ("high", "medium", "low", "unused"):
        usage_frequency = "medium"

    status = (data.get("status") or "active").strip().lower()
    if status not in ("active", "paused", "cancelled"):
        status = "active"

    next_billing_date = (data.get("next_billing_date") or (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")).strip()
    last_used_date = (data.get("last_used_date") or datetime.now().strftime("%Y-%m-%d")).strip()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO subscriptions
        (user_id, name, amount, billing_cycle, category, next_billing_date, last_used_date, usage_frequency, status, auto_detected, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (user_id, name, amount, billing_cycle, category, next_billing_date, last_used_date, usage_frequency, status, now_str),
    )
    sub_id = cur.lastrowid
    conn.commit()
    row = conn.execute("SELECT * FROM subscriptions WHERE id = ?", (sub_id,)).fetchone()
    conn.close()

    item = dict(row)
    item["monthly_cost"] = subscription_monthly_cost(item["amount"], item["billing_cycle"])
    item["annual_cost"] = round(item["monthly_cost"] * 12, 2)
    return jsonify({"message": "Subscription added!", "subscription": item}), 201


@app.route("/api/subscriptions/<int:sub_id>", methods=["PUT"])
@login_required
def api_update_subscription(sub_id: int):
    user_id = session["user_id"]
    data = request.get_json(silent=True) or {}

    conn = get_db()
    existing = conn.execute(
        "SELECT * FROM subscriptions WHERE id = ? AND user_id = ?",
        (sub_id, user_id),
    ).fetchone()
    if not existing:
        conn.close()
        return jsonify({"message": "Subscription not found."}), 404

    name = (data.get("name") if data.get("name") is not None else existing["name"]).strip()
    try:
        amount = float(data.get("amount", existing["amount"]))
    except (TypeError, ValueError):
        conn.close()
        return jsonify({"message": "Invalid subscription amount."}), 400
    if amount <= 0:
        conn.close()
        return jsonify({"message": "Amount must be greater than zero."}), 400

    billing_cycle = (data.get("billing_cycle") or existing["billing_cycle"]).lower()
    category = normalize_category(data.get("category") or existing["category"])
    next_billing_date = data.get("next_billing_date", existing["next_billing_date"])
    last_used_date = data.get("last_used_date", existing["last_used_date"])
    usage_frequency = (data.get("usage_frequency") or existing["usage_frequency"]).lower()
    status = (data.get("status") or existing["status"]).lower()

    conn.execute(
        """
        UPDATE subscriptions
        SET name = ?, amount = ?, billing_cycle = ?, category = ?,
            next_billing_date = ?, last_used_date = ?, usage_frequency = ?, status = ?
        WHERE id = ? AND user_id = ?
        """,
        (name, amount, billing_cycle, category, next_billing_date, last_used_date, usage_frequency, status, sub_id, user_id),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM subscriptions WHERE id = ?", (sub_id,)).fetchone()
    conn.close()

    item = dict(updated)
    item["monthly_cost"] = subscription_monthly_cost(item["amount"], item["billing_cycle"])
    item["annual_cost"] = round(item["monthly_cost"] * 12, 2)
    return jsonify({"message": "Subscription updated!", "subscription": item})


@app.route("/api/subscriptions/<int:sub_id>", methods=["DELETE"])
@login_required
def api_delete_subscription(sub_id: int):
    user_id = session["user_id"]
    conn = get_db()
    existing = conn.execute(
        "SELECT id FROM subscriptions WHERE id = ? AND user_id = ?",
        (sub_id, user_id),
    ).fetchone()
    if not existing:
        conn.close()
        return jsonify({"message": "Subscription not found."}), 404

    conn.execute("DELETE FROM subscriptions WHERE id = ? AND user_id = ?", (sub_id, user_id))
    conn.commit()
    conn.close()
    return jsonify({"message": "Subscription deleted."})


@app.route("/api/subscriptions/detect", methods=["POST"])
@login_required
def api_detect_subscriptions():
    """Auto-detect recurring subscriptions from transaction records and optionally save new ones."""
    user_id = session["user_id"]
    data = request.get_json(silent=True) or {}
    auto_add = data.get("auto_add", True)

    conn = get_db()
    txs = _fetch_user_transactions(conn, user_id)
    subs = _fetch_user_subscriptions(conn, user_id)
    candidates = detect_recurring_transactions(txs, subs)

    added = []
    if auto_add:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for cand in candidates:
            if cand["already_tracked"]:
                continue
            cur = conn.execute(
                """
                INSERT INTO subscriptions
                (user_id, name, amount, billing_cycle, category, next_billing_date, last_used_date, usage_frequency, status, auto_detected, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'medium', 'active', 1, ?)
                """,
                (
                    user_id,
                    cand["name"],
                    cand["amount"],
                    cand["billing_cycle"],
                    cand["category"],
                    cand["next_billing_date"],
                    cand["last_used_date"],
                    now_str,
                ),
            )
            row = conn.execute("SELECT * FROM subscriptions WHERE id = ?", (cur.lastrowid,)).fetchone()
            added.append(dict(row))
        conn.commit()

    conn.close()
    return jsonify({
        "message": f"Detected {len(candidates)} recurring pattern(s); added {len(added)} new subscription(s).",
        "candidates": candidates,
        "added": added,
        "added_count": len(added),
    })


@app.route("/api/subscriptions/recommendations", methods=["GET"])
@login_required
def api_subscription_recommendations():
    user_id = session["user_id"]
    target_month = (request.args.get("month") or datetime.now().strftime("%Y-%m")).strip()

    conn = get_db()
    user = get_current_user(conn)
    subs = _fetch_user_subscriptions(conn, user_id)
    txs = _fetch_user_transactions(conn, user_id)
    budgets = _fetch_user_budgets(conn, user_id)
    conn.close()

    comp = compare_budgets(budgets, txs, target_month)
    result = analyze_subscription_savings(
        subs,
        monthly_income=user["monthly_income"] if user else 0.0,
        monthly_budget=comp["overall"]["limit"],
        transactions=txs,
    )
    return jsonify(result)


# =========================================================
# 6 & 8. BUDGETS & EXCEEDED ALERTS
# =========================================================

@app.route("/api/budgets", methods=["GET"])
@login_required
def api_get_budgets():
    user_id = session["user_id"]
    target_month = (request.args.get("month") or datetime.now().strftime("%Y-%m")).strip()

    conn = get_db()
    budgets = _fetch_user_budgets(conn, user_id)
    txs = _fetch_user_transactions(conn, user_id)
    conn.close()

    comparison = compare_budgets(budgets, txs, target_month)
    return jsonify({
        "budgets": budgets,
        "comparison": comparison,
    })


@app.route("/api/budgets", methods=["POST"])
@login_required
def api_set_budgets():
    user_id = session["user_id"]
    data = request.get_json(silent=True) or {}
    month_scope = (data.get("month") or "ALL").strip() or "ALL"
    eval_month = month_scope if month_scope != "ALL" else datetime.now().strftime("%Y-%m")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    entries = []
    if isinstance(data.get("budgets"), dict):
        for cat, val in data["budgets"].items():
            if val is None or val == "":
                continue
            try:
                amt = float(val)
            except (TypeError, ValueError):
                return jsonify({"message": f"Invalid budget amount for {cat}."}), 400
            if amt < 0:
                return jsonify({"message": f"Budget for {cat} cannot be negative."}), 400
            norm_cat = "ALL" if str(cat).upper() == "ALL" else normalize_category(cat)
            entries.append((norm_cat, amt))
    else:
        raw_cat = data.get("category", "ALL")
        norm_cat = "ALL" if str(raw_cat).upper() == "ALL" else normalize_category(raw_cat)
        try:
            amt = float(data["amount"])
        except (KeyError, TypeError, ValueError):
            return jsonify({"message": "Valid budget amount is required."}), 400
        if amt <= 0:
            return jsonify({"message": "Budget amount must be greater than zero."}), 400
        entries.append((norm_cat, amt))

    if not entries:
        return jsonify({"message": "No budget entries provided."}), 400

    conn = get_db()
    for cat, amt in entries:
        if amt == 0:
            conn.execute(
                "DELETE FROM budgets WHERE user_id = ? AND category = ? AND month = ?",
                (user_id, cat, month_scope),
            )
        else:
            conn.execute(
                """
                INSERT INTO budgets (user_id, category, amount, month, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id, category, month)
                DO UPDATE SET amount = excluded.amount, updated_at = excluded.updated_at
                """,
                (user_id, cat, amt, month_scope, now_str),
            )

    triggered_alerts = evaluate_budget_alerts(conn, user_id, eval_month)
    conn.commit()
    budgets = _fetch_user_budgets(conn, user_id)
    txs = _fetch_user_transactions(conn, user_id)
    conn.close()

    return jsonify({
        "message": "Budget limits saved successfully!",
        "budgets": budgets,
        "comparison": compare_budgets(budgets, txs, eval_month),
        "alerts_triggered": triggered_alerts,
    })


@app.route("/api/budgets/<category>", methods=["DELETE"])
@login_required
def api_delete_budget(category: str):
    user_id = session["user_id"]
    month_scope = (request.args.get("month") or "ALL").strip() or "ALL"
    norm_cat = "ALL" if category.upper() == "ALL" else normalize_category(category)

    conn = get_db()
    conn.execute(
        "DELETE FROM budgets WHERE user_id = ? AND category = ? AND month = ?",
        (user_id, norm_cat, month_scope),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": f"Budget for {norm_cat} reset successfully."})


@app.route("/api/alerts", methods=["GET"])
@login_required
def api_get_alerts():
    user_id = session["user_id"]
    target_month = (request.args.get("month") or datetime.now().strftime("%Y-%m")).strip()

    conn = get_db()
    evaluate_budget_alerts(conn, user_id, target_month)
    conn.commit()
    rows = conn.execute(
        "SELECT * FROM alerts WHERE user_id = ? ORDER BY is_read ASC, id DESC",
        (user_id,),
    ).fetchall()
    conn.close()

    alerts = [dict(r) for r in rows]
    unread_count = sum(1 for a in alerts if not a["is_read"])
    return jsonify({"alerts": alerts, "unread_count": unread_count})


@app.route("/api/alerts/<int:alert_id>/read", methods=["POST"])
@login_required
def api_mark_alert_read(alert_id: int):
    user_id = session["user_id"]
    conn = get_db()
    conn.execute(
        "UPDATE alerts SET is_read = 1 WHERE id = ? AND user_id = ?",
        (alert_id, user_id),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "Alert marked as read."})


@app.route("/api/alerts/read-all", methods=["POST"])
@login_required
def api_mark_all_alerts_read():
    user_id = session["user_id"]
    conn = get_db()
    conn.execute("UPDATE alerts SET is_read = 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "All alerts marked as read."})


# =========================================================
# 5, 7, 10. SUMMARIES, ANOMALIES, PREDICTION & DASHBOARD
# =========================================================

@app.route("/api/summaries/monthly", methods=["GET"])
@login_required
def api_monthly_summary():
    user_id = session["user_id"]
    target_month = (request.args.get("month") or datetime.now().strftime("%Y-%m")).strip()

    conn = get_db()
    txs = _fetch_user_transactions(conn, user_id)
    subs = _fetch_user_subscriptions(conn, user_id)
    conn.close()

    return jsonify(build_monthly_summary(txs, subs, target_month))


@app.route("/api/anomalies", methods=["GET"])
@login_required
def api_anomalies():
    user_id = session["user_id"]
    target_month = (request.args.get("month") or datetime.now().strftime("%Y-%m")).strip()

    conn = get_db()
    txs = _fetch_user_transactions(conn, user_id)
    conn.close()

    anomalies = detect_anomalies(txs, target_month)
    return jsonify({
        "month": target_month,
        "count": len(anomalies),
        "anomalies": anomalies,
    })


@app.route("/api/prediction", methods=["GET"])
@login_required
def api_prediction():
    user_id = session["user_id"]
    target_month = (request.args.get("month") or datetime.now().strftime("%Y-%m")).strip()

    conn = get_db()
    txs = _fetch_user_transactions(conn, user_id)
    budgets = _fetch_user_budgets(conn, user_id)
    conn.close()

    return jsonify(_compute_prediction(txs, budgets, target_month))


@app.route("/api/afford", methods=["POST"])
@login_required
def api_afford():
    user_id = session["user_id"]
    data = request.get_json(silent=True) or {}
    target_month = (data.get("month") or datetime.now().strftime("%Y-%m")).strip()

    try:
        amount = float(data["amount"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"message": "Please enter a valid positive amount."}), 400
    if amount <= 0:
        return jsonify({"message": "Please enter an amount greater than zero."}), 400

    conn = get_db()
    txs = _fetch_user_transactions(conn, user_id)
    budgets = _fetch_user_budgets(conn, user_id)
    conn.close()

    comp = compare_budgets(budgets, txs, target_month)
    overall = comp["overall"]
    if overall["limit"] <= 0:
        return jsonify({"message": "Please set your monthly budget first."}), 400

    pred = _compute_prediction(txs, budgets, target_month)
    days_rem = max(pred["days_remaining"], 1)
    remaining = overall["remaining"]
    daily_rec = max(remaining, 0) / days_rem

    if amount > remaining:
        status = "danger"
        message = (
            f"Not recommended. ₹{amount:.2f} exceeds your remaining monthly budget "
            f"of ₹{max(remaining, 0):.2f}."
        )
    elif amount <= daily_rec:
        status = "safe"
        message = (
            f"Affordable! ₹{amount:.2f} fits comfortably within your ₹{daily_rec:.2f}/day "
            f"recommended spending limit."
        )
    else:
        status = "warning"
        message = (
            f"Caution: ₹{amount:.2f} fits inside your remaining ₹{remaining:.2f} budget, "
            f"but exceeds your ₹{daily_rec:.2f}/day guideline."
        )

    return jsonify({
        "status": status,
        "message": message,
        "budget": overall["limit"],
        "spent": overall["actual"],
        "remaining": remaining,
        "days_remaining": days_rem,
        "daily_recommendation": round(daily_rec, 2),
    })


@app.route("/api/dashboard", methods=["GET"])
@login_required
def api_dashboard():
    user_id = session["user_id"]
    target_month = (request.args.get("month") or datetime.now().strftime("%Y-%m")).strip()

    conn = get_db()
    user = get_current_user(conn)
    txs = _fetch_user_transactions(conn, user_id)
    budgets = _fetch_user_budgets(conn, user_id)
    subs = _fetch_user_subscriptions(conn, user_id)

    evaluate_budget_alerts(conn, user_id, target_month)
    conn.commit()
    alert_rows = conn.execute(
        "SELECT * FROM alerts WHERE user_id = ? ORDER BY is_read ASC, id DESC",
        (user_id,),
    ).fetchall()
    conn.close()

    alerts = [dict(r) for r in alert_rows]
    summary = build_monthly_summary(txs, subs, target_month)
    budget_comp = compare_budgets(budgets, txs, target_month)
    anomalies = detect_anomalies(txs, target_month)
    sub_savings = analyze_subscription_savings(
        subs,
        monthly_income=user["monthly_income"] if user else 0.0,
        monthly_budget=budget_comp["overall"]["limit"],
        transactions=txs,
    )
    prediction = _compute_prediction(txs, budgets, target_month)

    return jsonify({
        "user": user,
        "month": target_month,
        "summary": summary,
        "budget_comparison": budget_comp,
        "anomalies": anomalies,
        "alerts": alerts,
        "unread_alerts": sum(1 for a in alerts if not a["is_read"]),
        "subscriptions": subs,
        "subscription_savings": sub_savings,
        "prediction": prediction,
    })


@app.route("/api/demo-seed", methods=["POST"])
@login_required
def api_demo_seed():
    """Populate realistic multi-month sample data for the logged-in user."""
    user_id = session["user_id"]
    now = datetime.now()
    cur_m = now.strftime("%Y-%m")
    prev_dt = (now.replace(day=1) - timedelta(days=1))
    prev_m = prev_dt.strftime("%Y-%m")
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db()
    # Update income/goal if unset
    conn.execute(
        """
        UPDATE users
        SET monthly_income = CASE WHEN monthly_income <= 0 THEN 65000 ELSE monthly_income END,
            savings_goal = CASE WHEN savings_goal <= 0 THEN 15000 ELSE savings_goal END
        WHERE id = ?
        """,
        (user_id,),
    )

    sample_txs = [
        # Previous month baseline
        (1200, "Food", "Grocery Basket", "BigBasket", "UPI", f"{prev_m}-04 11:00:00", 0),
        (450, "Food", "Swiggy dinner biryani", "Swiggy", "UPI", f"{prev_m}-12 20:30:00", 0),
        (900, "Travel", "Metro & cab commute", "Uber", "UPI", f"{prev_m}-08 09:15:00", 0),
        (1500, "Utilities", "BESCOM Electricity Bill", "BESCOM", "NetBanking", f"{prev_m}-05 10:00:00", 1),
        (999, "Utilities", "JioFiber Broadband", "JioFiber", "UPI", f"{prev_m}-10 10:00:00", 1),
        (649, "Entertainment", "Netflix Monthly Plan", "Netflix", "Card", f"{prev_m}-06 08:00:00", 1),
        (119, "Entertainment", "Spotify Premium", "Spotify", "Card", f"{prev_m}-07 08:00:00", 1),
        (1800, "Shopping", "Casual shirts", "Myntra", "Card", f"{prev_m}-18 16:00:00", 0),
        # Current month transactions (including unusual outlier, duplicate, and category spike)
        (420, "Food", "Lunch with team", "Zomato", "UPI", f"{cur_m}-02 13:15:00", 0),
        (1350, "Food", "Weekly groceries", "Blinkit", "UPI", f"{cur_m}-04 18:00:00", 0),
        (380, "Food", "Coffee & snacks", "Starbucks", "Card", f"{cur_m}-06 17:00:00", 0),
        (1680, "Utilities", "BESCOM Electricity Bill", "BESCOM", "NetBanking", f"{cur_m}-05 10:00:00", 1),
        (999, "Utilities", "JioFiber Broadband", "JioFiber", "UPI", f"{cur_m}-10 10:00:00", 1),
        (649, "Entertainment", "Netflix Monthly Plan", "Netflix", "Card", f"{cur_m}-06 08:00:00", 1),
        (119, "Entertainment", "Spotify Premium", "Spotify", "Card", f"{cur_m}-07 08:00:00", 1),
        (850, "Travel", "Airport Uber cab", "Uber", "UPI", f"{cur_m}-08 07:30:00", 0),
        (850, "Travel", "Airport Uber cab", "Uber", "UPI", f"{cur_m}-09 07:45:00", 0),
        (6200, "Shopping", "Designer Sneakers Impulse Buy", "Amazon", "Card", f"{cur_m}-11 21:10:00", 0),
        (1950, "Shopping", "Home electronics accessories", "Flipkart", "Card", f"{cur_m}-13 14:20:00", 0),
    ]

    for amt, cat, desc, merch, method, dt_str, is_rec in sample_txs:
        conn.execute(
            """
            INSERT INTO expenses
            (user_id, amount, category, description, merchant, payment_method, date, is_recurring, source, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'demo', ?)
            """,
            (user_id, amt, cat, desc, merch, method, dt_str, is_rec, now_str),
        )

    demo_budgets = [
        ("ALL", 15000),
        ("Food", 3500),
        ("Travel", 2000),
        ("Shopping", 5000),
        ("Utilities", 3000),
        ("Entertainment", 1200),
    ]
    for cat, amt in demo_budgets:
        conn.execute(
            """
            INSERT INTO budgets (user_id, category, amount, month, updated_at)
            VALUES (?, ?, ?, 'ALL', ?)
            ON CONFLICT(user_id, category, month)
            DO UPDATE SET amount = excluded.amount, updated_at = excluded.updated_at
            """,
            (user_id, cat, amt, now_str),
        )

    old_date = (now - timedelta(days=60)).strftime("%Y-%m-%d")
    next_date = (now + timedelta(days=12)).strftime("%Y-%m-%d")
    demo_subs = [
        ("Netflix", 649, "monthly", "Entertainment", next_date, now.strftime("%Y-%m-%d"), "high", "active"),
        ("Spotify Premium", 119, "monthly", "Entertainment", next_date, old_date, "low", "active"),
        ("Disney+ Hotstar", 299, "monthly", "Entertainment", next_date, old_date, "unused", "active"),
        ("JioFiber Broadband", 999, "monthly", "Utilities", next_date, now.strftime("%Y-%m-%d"), "high", "active"),
        ("Gym Membership", 1500, "monthly", "Other", next_date, old_date, "unused", "active"),
    ]
    for name, amt, cycle, cat, n_dt, l_dt, usage, status in demo_subs:
        exists = conn.execute(
            "SELECT id FROM subscriptions WHERE user_id = ? AND LOWER(name) = LOWER(?)",
            (user_id, name),
        ).fetchone()
        if not exists:
            conn.execute(
                """
                INSERT INTO subscriptions
                (user_id, name, amount, billing_cycle, category, next_billing_date, last_used_date, usage_frequency, status, auto_detected, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (user_id, name, amt, cycle, cat, n_dt, l_dt, usage, status, now_str),
            )

    evaluate_budget_alerts(conn, user_id, cur_m)
    conn.commit()
    conn.close()

    return jsonify({"message": "Demo transactions, budgets, subscriptions, and alerts loaded!"})


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
