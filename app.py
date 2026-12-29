import calendar
import math
import sqlite3
from datetime import date, datetime

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from database.db import (
    CATEGORIES,
    add_expense as insert_expense,
    authenticate_user,
    create_user,
    delete_expense as remove_expense_row,
    get_db,
    get_expense_by_id,
    get_user_month_by_category,
    get_user_month_total,
    get_user_monthly_totals,
    get_user_recent_expenses,
    get_user_range_by_category,
    get_user_range_total,
    get_user_total,
    init_db,
    seed_db,
    update_expense,
)

app = Flask(__name__)

# Dev-only secret key so flash()/sessions work (spec 02 — replace for production).
app.secret_key = "spendly-dev-secret-key-change-in-production"

# Ensure the database is created and seeded before any route is used.
with app.app_context():
    init_db()
    seed_db()


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    # 1. All fields must be non-empty.
    if not (name and email and password and confirm_password):
        flash("Please fill in all fields.")
        return render_template("register.html", name=name, email=email)

    # 2. Passwords must match.
    if password != confirm_password:
        flash("Passwords do not match.")
        return render_template("register.html", name=name, email=email)

    # 3. Email must not already be registered (UNIQUE constraint).
    try:
        create_user(name, email, password)
    except sqlite3.IntegrityError:
        flash("Email already registered.")
        return render_template("register.html", name=name, email=email)

    flash("Account created! Sign in to continue.")
    return redirect(url_for("login"))


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        # Already signed in? Bounce straight to the profile.
        if session.get("user_id"):
            return redirect(url_for("profile"))
        return render_template("login.html")

    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")

    # 1. Both fields must be present.
    if not (email and password):
        flash("Please enter your email and password.")
        return render_template("login.html", email=email)

    # 2. Verify the credentials.
    user = authenticate_user(email, password)
    if user is None:
        # Generic on purpose — don't reveal whether the email or password
        # was the wrong one.
        flash("Invalid email or password.")
        return render_template("login.html", email=email)

    session["user_id"] = user["id"]
    session["name"] = user["name"]
    flash(f"Welcome back, {user['name']}!", category="success")
    return redirect(url_for("profile"))


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/logout", methods=["GET"])
def logout():
    session.clear()
    flash("Signed out.", category="success")
    return redirect(url_for("landing"))


def _parse_iso_date(value):
    """Parse a `YYYY-MM-DD` query param; None when absent or malformed (spec 06).

    A malformed value must not crash the route — it falls back to the
    unfiltered view, same as an absent one.
    """
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _month_start(months_back, today):
    """First day of the month that is `months_back` calendar months before `today`.

    Reuses _dashboard_data's divmod idiom, which yields a 0-based month
    index (as calendar.month_abbr[m] expects) — add 1 for date().
    """
    y, m = divmod(today.year * 12 + (today.month - 1) - months_back, 12)
    return date(y, m + 1, 1)


def _preset_windows(today):
    """Spec 06 quick-select presets, as template-ready link data.

    Windows use calendar-month boundaries and end today: "This Month"
    starts on the 1st of the current month; "Last N Months" on the 1st of
    the month N-1 months ago. "All Time" carries no query params, so the
    URL is a clean /profile.
    """
    presets = [
        {"key": "this_month", "label": "This Month",
         "from": _month_start(0, today), "to": today},
        {"key": "last_3", "label": "Last 3 Months",
         "from": _month_start(2, today), "to": today},
        {"key": "last_6", "label": "Last 6 Months",
         "from": _month_start(5, today), "to": today},
        {"key": "all", "label": "All Time",
         "from": None, "to": None},
    ]
    for p in presets:
        params = {}
        if p["from"] is not None:
            params = {"date_from": p["from"].isoformat(), "date_to": p["to"].isoformat()}
        p["url"] = url_for("profile", **params)
    return presets


def _range_label(start, end):
    """Human label for a custom range, e.g. "Nov 1 – Dec 25, 2026".

    Only ever called for custom ranges, which always have both bounds
    (single-sided ranges fall back to the unfiltered view — see
    _resolve_profile_filter).
    """
    if start.year == end.year:
        return f"{start:%b} {start.day} – {end:%b} {end.day}, {end.year}"
    return f"{start:%b} {start.day}, {start.year} – {end:%b} {end.day}, {end.year}"


def _resolve_profile_filter(args, today):
    """Validate ?date_from / ?date_to for /profile (spec 06).

    Returns (date_from, date_to, active_key, range_label) as ISO strings /
    None. Absent or malformed params silently fall back to the unfiltered
    view; a start-after-end range falls back too, but flashes a visible
    error.
    """
    start = _parse_iso_date(args.get("date_from"))
    end = _parse_iso_date(args.get("date_to"))
    if start is not None and end is not None and start > end:
        flash("Start date must be before end date.")
        start = end = None
    elif start is None or end is None:
        # Spec 06: an absent/malformed bound means "All Time" — a
        # single-sided range is treated as unfiltered, not a one-sided bound.
        start = end = None

    presets = _preset_windows(today)
    match = next((p for p in presets if p["from"] == start and p["to"] == end), None)
    if match is not None:
        active_key, label = match["key"], (None if match["key"] == "all" else match["label"])
    else:
        active_key, label = "custom", _range_label(start, end)
    return (start.isoformat() if start else None,
            end.isoformat() if end else None,
            active_key, label)


def _dashboard_data(user_id, date_from=None, date_to=None, range_label=None):
    """Gather everything /profile renders: totals, categories, trend, recent.

    When a date range is active (spec 06) the primary tile, category
    breakdown and recent transactions reflect it; the 6-month trend and
    the all-time tile stay unfiltered.
    """
    today = date.today()
    ym = today.strftime("%Y-%m")

    if date_from is not None or date_to is not None:
        month_total, month_count = get_user_range_total(user_id, date_from, date_to)
        by_cat = get_user_range_by_category(user_id, date_from, date_to)
    else:
        month_total, month_count = get_user_month_total(user_id, ym)
        by_cat = get_user_month_by_category(user_id, ym)
    all_time_total = get_user_total(user_id)

    # Category bars for the primary period — always show all 7 categories.
    categories = []
    for i, name in enumerate(CATEGORIES):
        total = by_cat.get(name, 0.0)
        pct = (total / month_total * 100) if month_total > 0 else 0
        categories.append({
            "name": name,
            "total": total,
            "pct": round(pct, 1),
            "color": f"--cat-{i + 1}",
        })

    # 6-month trend (oldest first) — deliberately unfiltered (spec 06).
    months = []
    for offset in range(5, -1, -1):
        y, m = divmod(today.year * 12 + (today.month - 1) - offset, 12)
        months.append({"key": f"{y:04d}-{m:02d}",
                      "label": calendar.month_abbr[m]})
    totals = get_user_monthly_totals(user_id, [m["key"] for m in months])
    peak = max((totals.get(k, 0) for k in [m["key"] for m in months]), default=0)
    for m in months:
        t = totals.get(m["key"], 0.0)
        m["total"] = t
        m["pct"] = round((t / peak * 100), 1) if peak > 0 else 0
    trend = months

    recent = get_user_recent_expenses(user_id, 8, date_from, date_to)

    return {
        "month_label": today.strftime("%B %Y"),
        "month_total": month_total,
        "month_count": month_count,
        "all_time_total": all_time_total,
        "categories": categories,
        "trend": trend,
        "recent": recent,
        "month_total_is_zero": month_total == 0,
        "range_label": range_label,
    }


@app.route("/profile")
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    user_id = session["user_id"]
    today = date.today()
    date_from, date_to, active_filter, range_label = _resolve_profile_filter(
        request.args, today)
    ctx = _dashboard_data(user_id, date_from, date_to, range_label)
    ctx.update(
        presets=_preset_windows(today),
        active_filter=active_filter,
        range_label=range_label,
        date_from=date_from,
        date_to=date_to,
    )
    return render_template("profile.html", **ctx)


@app.route("/analytics")
def analytics():
    """Analytics placeholder — Coming Soon page (login required)."""
    if not session.get("user_id"):
        return redirect(url_for("login"))
    return render_template("analytics.html")


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    if request.method == "GET":
        return render_template(
            "add_expense.html",
            categories=CATEGORIES,
            today=date.today().isoformat(),
        )

    # ---- POST: validated insert + redirect (PRG pattern) ----
    amount_raw = request.form.get("amount", "").strip()
    category = request.form.get("category", "").strip()
    date_raw = request.form.get("date", "").strip()
    description = request.form.get("description", "").strip() or None

    try:
        amount = float(amount_raw)
    except (ValueError, TypeError):
        amount = None
    if amount is None or not math.isfinite(amount) or amount <= 0:
        flash("Amount must be a number greater than 0.")
        return _add_expense_form(amount_raw, category, date_raw, description)

    if category not in CATEGORIES:
        flash("Please choose a valid category.")
        return _add_expense_form(amount_raw, category, date_raw, description)

    try:
        date.fromisoformat(date_raw)  # must be a real YYYY-MM-DD date
    except ValueError:
        flash("Please choose a valid date.")
        return _add_expense_form(amount_raw, category, date_raw, description)

    insert_expense(session["user_id"], amount, category, date_raw, description)
    flash("Expense added.", category="success")
    return redirect(url_for("profile"))


def _add_expense_form(amount, category, date, description):
    """Re-render the add-expense form preserving entered (non-password) values."""
    return render_template(
        "add_expense.html",
        categories=CATEGORIES,
        amount=amount,
        category=category,
        date=date,
        description=description or "",
    )


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    if not session.get("user_id"):
        return redirect(url_for("login"))

    user_id = session["user_id"]
    expense = get_expense_by_id(id, user_id)
    # Missing or someone else's expense → 404, never leak its values.
    if expense is None:
        abort(404)

    if request.method == "GET":
        return render_template(
            "edit_expense.html",
            expense=expense,
            expense_id=id,
            categories=CATEGORIES,
            amount=expense["amount"],
            category=expense["category"],
            date=expense["date"],
            description=expense["description"] or "",
        )

    # ---- POST: validated update + redirect (PRG pattern) ----
    amount_raw = request.form.get("amount", "").strip()
    category = request.form.get("category", "").strip()
    date_raw = request.form.get("date", "").strip()
    description = request.form.get("description", "").strip() or None

    try:
        amount = float(amount_raw)
    except (ValueError, TypeError):
        amount = None
    if amount is None or not math.isfinite(amount) or amount <= 0:
        flash("Amount must be a number greater than 0.")
        return _edit_expense_form(id, expense, amount_raw, category, date_raw, description)

    if category not in CATEGORIES:
        flash("Please choose a valid category.")
        return _edit_expense_form(id, expense, amount_raw, category, date_raw, description)

    try:
        date.fromisoformat(date_raw)  # must be a real YYYY-MM-DD date
    except ValueError:
        flash("Please choose a valid date.")
        return _edit_expense_form(id, expense, amount_raw, category, date_raw, description)

    update_expense(id, user_id, amount, category, date_raw, description)
    flash("Expense updated.", category="success")
    return redirect(url_for("profile"))


def _edit_expense_form(expense_id, expense, amount, category, date, description):
    """Re-render the edit form with the submitted (non-password) values."""
    return render_template(
        "edit_expense.html",
        expense=expense,
        expense_id=expense_id,
        categories=CATEGORIES,
        amount=amount,
        category=category,
        date=date,
        description=description or "",
    )


@app.route("/expenses/<int:id>/delete", methods=["POST"])
def delete_expense(id):
    if not session.get("user_id"):
        return redirect(url_for("login"))

    user_id = session["user_id"]
    # Missing or someone else's expense → 404, same ownership gate as Step 8.
    if get_expense_by_id(id, user_id) is None:
        abort(404)

    remove_expense_row(id, user_id)
    flash("Expense deleted.", category="success")
    return redirect(url_for("profile"))


if __name__ == "__main__":
    app.run(debug=True, port=5001)
