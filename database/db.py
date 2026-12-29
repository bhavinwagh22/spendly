"""Data-layer foundation for Spendly.

Implements get_db(), init_db() and seed_db() as specified in
.claude/specs/01-database-setup.md.
"""

import calendar
import sqlite3
from datetime import date
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

# DB lives in the project root, resolved relative to this file so it works
# regardless of the process's current working directory.
DB_PATH = Path(__file__).resolve().parent.parent / "spendly.db"

# Fixed category list from the spec (Section 10).
CATEGORIES = ["Food", "Transport", "Bills", "Health", "Entertainment", "Shopping", "Other"]


def get_db():
    """Return a SQLite connection with dict-like rows and FK enforcement on."""
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create both tables if they don't exist. Safe to call repeatedly."""
    conn = get_db()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL,
                email         TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at    TEXT DEFAULT (datetime('now'))
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL,
                amount      REAL NOT NULL,
                category    TEXT NOT NULL,
                date        TEXT NOT NULL,
                description TEXT,
                created_at  TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def seed_db():
    """Insert one demo user and 8 sample expenses. No-ops if already seeded."""
    conn = get_db()
    try:
        # Seed once only: any existing user means the DB was already seeded.
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return

        cur = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Demo User", "demo@spendly.com", generate_password_hash("demo123")),
        )
        user_id = cur.lastrowid

        # 8 expenses across the current calendar month: one per category
        # (7 fixed categories) plus a second Food entry.
        today = date.today()
        _, last_day = calendar.monthrange(today.year, today.month)
        # Evenly spaced day offsets (4, 8, 12, 16, 19, 23, 27, 30 in a 31-day
        # month) — always within the current month, never into the previous one.
        days = [max(1, min(last_day, round((i + 1) * last_day / 8))) for i in range(8)]
        samples = [
            # (amount, category, description)
            (420.50, "Food", "Lunch at cafe"),
            (150.00, "Transport", "Metro card top-up"),
            (899.00, "Bills", "Electricity bill"),
            (350.00, "Health", "Pharmacy"),
            (1200.00, "Entertainment", "Movie tickets"),
            (2300.00, "Shopping", "T-shirt online"),
            (120.00, "Other", "Stationery"),
            (640.00, "Food", "Groceries"),
        ]
        for (amount, category, desc), day in zip(samples, days):
            expense_date = date(today.year, today.month, day)
            conn.execute(
                "INSERT INTO expenses (user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, amount, category, expense_date.isoformat(), desc),
            )
        conn.commit()
    finally:
        conn.close()


def create_user(name, email, password):
    """Insert a new user with a hashed password; return the new user's id.

    Relies on the UNIQUE constraint on users.email — a duplicate raises
    sqlite3.IntegrityError, which the app layer catches.
    """
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, generate_password_hash(password)),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def _range_clauses(date_from, date_to):
    """Return (sql_fragment, params) for optional inclusive date-range bounds.

    ISO `YYYY-MM-DD` TEXT dates compare correctly with `>=`/`<=`. Empty
    fragment + empty list when both bounds are absent, so the unfiltered
    query stays byte-identical to its pre-filter form.
    """
    fragment = ""
    params = []
    if date_from is not None:
        fragment += " AND date >= ?"
        params.append(date_from)
    if date_to is not None:
        fragment += " AND date <= ?"
        params.append(date_to)
    return fragment, params


def get_user_total(user_id):
    """All-time total of the user's expenses (0 if none)."""
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total "
            "FROM expenses WHERE user_id = ?",
            (user_id,)).fetchone()
        return row["total"]
    finally:
        conn.close()


def get_user_month_total(user_id, ym):
    """Total and count of expenses in one month. `ym` is 'YYYY-MM'.

    Returns (total, count).
    """
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count "
            "FROM expenses WHERE user_id = ? AND substr(date, 1, 7) = ?",
            (user_id, ym)).fetchone()
        return row["total"], row["count"]
    finally:
        conn.close()


def get_user_month_by_category(user_id, ym):
    """{category: total} for one month ('YYYY-MM'). Missing = no spending."""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT category, SUM(amount) AS total "
            "FROM expenses WHERE user_id = ? AND substr(date, 1, 7) = ? "
            "GROUP BY category",
            (user_id, ym)).fetchall()
        return {r["category"]: r["total"] for r in rows}
    finally:
        conn.close()


def get_user_range_total(user_id, date_from=None, date_to=None):
    """Total and count of expenses within an inclusive date range.

    Bounds are ISO `YYYY-MM-DD` strings passed to parameterised queries.
    Either bound may be None (open-ended range). Returns (total, count);
    total is 0 and count 0 when the user has no expenses in range.
    """
    fragment, params = _range_clauses(date_from, date_to)
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count "
            "FROM expenses WHERE user_id = ?" + fragment + " ",
            [user_id, *params]).fetchone()
        return row["total"], row["count"]
    finally:
        conn.close()


def get_user_range_by_category(user_id, date_from=None, date_to=None):
    """{category: total} for expenses within an inclusive date range.

    Missing categories mean no spending in range (caller fills zeros, as
    with get_user_month_by_category).
    """
    fragment, params = _range_clauses(date_from, date_to)
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT category, SUM(amount) AS total FROM expenses "
            "WHERE user_id = ?" + fragment + " GROUP BY category",
            [user_id, *params]).fetchall()
        return {r["category"]: r["total"] for r in rows}
    finally:
        conn.close()


def get_user_recent_expenses(user_id, limit=8, date_from=None, date_to=None):
    """Latest expenses for the user, newest first (date desc, id desc).

    Optional inclusive date-range bounds; ordering and limit are unchanged.
    With both bounds None the query is identical to the pre-filter form.
    """
    fragment, params = _range_clauses(date_from, date_to)
    conn = get_db()
    try:
        return conn.execute(
            "SELECT * FROM expenses WHERE user_id = ?" + fragment + " "
            "ORDER BY date DESC, id DESC LIMIT ?",
            [user_id, *params, limit]).fetchall()
    finally:
        conn.close()


def get_user_monthly_totals(user_id, ym_keys):
    """{ 'YYYY-MM': total } for the given month keys (oldest→newest)."""
    if not ym_keys:
        return {}
    placeholders = ",".join("?" * len(ym_keys))
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT substr(date, 1, 7) AS ym, SUM(amount) AS total "
            "FROM expenses WHERE user_id = ? AND substr(date, 1, 7) IN ("
            + placeholders + ") GROUP BY ym",
            [user_id, *ym_keys]).fetchall()
        return {r["ym"]: r["total"] for r in rows}
    finally:
        conn.close()


def add_expense(user_id, amount, category, date_iso, description):
    """Insert one expense; return the new row's id."""
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, date_iso, description))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_expense_by_id(expense_id, user_id):
    """Fetch one of the user's expenses by id; None if not found or not owned."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT * FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, user_id)).fetchone()
    finally:
        conn.close()


def update_expense(expense_id, user_id, amount, category, date_iso, description):
    """Update one of the user's expenses in place.

    The WHERE clause is scoped to both id and user_id as a second ownership
    guard; returns the number of rows affected (0 when the expense does not
    exist or belongs to another user — no error is raised).
    """
    conn = get_db()
    try:
        cur = conn.execute(
            "UPDATE expenses SET amount = ?, category = ?, date = ?, "
            "description = ? WHERE id = ? AND user_id = ?",
            (amount, category, date_iso, description, expense_id, user_id))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def delete_expense(expense_id, user_id):
    """Delete one of the user's expenses.

    WHERE is scoped to both id and user_id as a second ownership guard;
    returns the number of rows affected (0 when the expense is missing or
    belongs to another user — no error is raised).
    """
    conn = get_db()
    try:
        cur = conn.execute(
            "DELETE FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, user_id))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def authenticate_user(email, password):
    """Look up a user by email and verify the password.

    Returns the sqlite3.Row if the credentials are valid, otherwise None.
    Parameterised query only — no f-strings in SQL.
    """
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row is not None and check_password_hash(row["password_hash"], password):
            return row
        return None
    finally:
        conn.close()
