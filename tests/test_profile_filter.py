"""End-to-end verification for Step 06: date-range filter on /profile."""

import calendar
import importlib
from datetime import date, timedelta

import pytest


@pytest.fixture
def client():
    import app as app_module

    importlib.reload(app_module)
    return app_module.app.test_client()


def _login(client, email="demo@spendly.com", password="demo123"):
    resp = client.post("/login", data={"email": email, "password": password})
    assert resp.status_code == 302, f"login failed: {resp.status_code}"


# ----------------------------------------------------------------- #
# Helpers — expectations derived from the isolated seeded DB        #
# ----------------------------------------------------------------- #

def _demo_expenses():
    """All demo-user expenses in the test DB, as plain dicts."""
    import database.db as db

    conn = db.get_db()
    try:
        user = conn.execute(
            "SELECT id FROM users WHERE email = 'demo@spendly.com'"
        ).fetchone()
        rows = conn.execute(
            "SELECT amount, category, date, description FROM expenses "
            "WHERE user_id = ? ORDER BY date, id",
            (user["id"],),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _in_range(rows, date_from, date_to):
    """Rows inside the inclusive ISO `YYYY-MM-DD` window."""
    lo, hi = date_from.isoformat(), date_to.isoformat()
    return [r for r in rows if lo <= r["date"] <= hi]


def _fmt(amount):
    """The template renders amounts as `₹{:,.2f}`."""
    return f"₹{amount:,.2f}"


def _count_text(n):
    return f"{n} expense" if n == 1 else f"{n} expenses"


def _month_start(months_back, today):
    """First day of the calendar month `months_back` months before `today`."""
    y, m = divmod(today.year * 12 + (today.month - 1) - months_back, 12)
    return date(y, m + 1, 1)


def _preset_url(months_back, today):
    """The URL the quick-select preset links to (calendar-month window ending today)."""
    return (f"/profile?date_from={_month_start(months_back, today).isoformat()}"
            f"&date_to={today.isoformat()}")


def _custom_label(frm, to):
    """Human label for a same-year custom range, as shown in the tiles/cards."""
    assert frm.year == to.year, "tests only use same-year custom ranges"
    return f"{frm:%b} {frm.day} – {to:%b} {to.day}, {to.year}"


def _assert_unfiltered(body, rows):
    """Unfiltered ("All Time") view: tiles/count/categories/recent over all rows."""
    total = sum(r["amount"] for r in rows)
    assert _fmt(total) in body, "unfiltered total missing"
    assert f'class="dash-tile-meta">{_count_text(len(rows))}<' in body
    for r in rows:
        assert r["description"] in body, f"unfiltered view lost {r['description']!r}"
    # active state: "All Time" preset, custom form not highlighted
    assert 'class="dash-filter-preset is-active">All Time<' in body
    assert body.count("dash-filter-preset is-active") == 1
    assert "dash-filter-custom is-active" not in body
    # tile 1 falls back to the "This month" label when no range is active
    assert 'class="dash-tile-label">This month<' in body


def _assert_filtered(body, rows, sel):
    """Tiles, category breakdown and recent list reflect exactly the in-range rows."""
    out = [r for r in rows if r not in sel]
    total = sum(r["amount"] for r in sel)
    assert _fmt(total) in body, "filtered total does not match in-range rows"
    assert f'class="dash-tile-meta">{_count_text(len(sel))}<' in body
    for r in sel:
        assert r["description"] in body, f"in-range expense missing: {r['description']!r}"
    for r in out:
        assert r["description"] not in body, f"out-of-range expense leaked: {r['description']!r}"
    # per-category totals are computed from in-range rows only
    by_cat, out_only = {}, {}
    for r in sel:
        by_cat[r["category"]] = by_cat.get(r["category"], 0.0) + r["amount"]
    for r in out:
        if r["category"] not in by_cat:
            out_only[r["category"]] = out_only.get(r["category"], 0.0) + r["amount"]
    for name, amt in by_cat.items():
        assert _fmt(amt) in body, f"in-range {name} total not shown"
    for name, amt in out_only.items():
        assert _fmt(amt) not in body, f"out-of-range {name} total leaked"


def _assert_preset_active(body, label):
    assert f'class="dash-filter-preset is-active">{label}<' in body
    assert body.count("dash-filter-preset is-active") == 1
    assert "dash-filter-custom is-active" not in body
    # tile 1 and the category card carry the active preset label
    assert f'class="dash-tile-label">{label}<' in body
    assert f'class="dash-card-sub">{label}<' in body


# ----------------------------------------------------------------- #
# Access control                                                    #
# ----------------------------------------------------------------- #

def test_profile_filter_requires_auth(client):
    today = date.today()
    url = f"/profile?date_from={today.isoformat()}&date_to={today.isoformat()}"
    resp = client.get(url)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


# ----------------------------------------------------------------- #
# Unfiltered parity (no params == "All Time" == pre-filter Step 5)  #
# ----------------------------------------------------------------- #

def test_no_params_shows_unfiltered_parity(client):
    _login(client)
    today = date.today()
    rows = _demo_expenses()
    body = client.get("/profile").data.decode()

    _assert_unfiltered(body, rows)

    # filter bar carries the custom form (inactive) with both date inputs
    assert 'class="dash-filter-custom"' in body
    assert 'name="date_from"' in body
    assert 'name="date_to"' in body
    assert "Apply" in body

    # all 7 categories stay listed in the breakdown
    for cat in ["Food", "Transport", "Bills", "Health",
                "Entertainment", "Shopping", "Other"]:
        assert cat in body

    # 6-month trend is unfiltered: 6 month labels still present
    for offset in range(6):
        y, m = divmod(today.year * 12 + (today.month - 1) - offset, 12)
        assert calendar.month_abbr[m] in body


# ----------------------------------------------------------------- #
# Quick-select preset windows                                       #
# ----------------------------------------------------------------- #

def test_this_month_preset_filters_all_sections(client):
    _login(client)
    today = date.today()
    rows = _demo_expenses()
    sel = _in_range(rows, _month_start(0, today), today)
    body = client.get(_preset_url(0, today)).data.decode()

    _assert_filtered(body, rows, sel)
    _assert_preset_active(body, "This Month")


def test_last_3_months_preset_filters_all_sections(client):
    _login(client)
    today = date.today()
    rows = _demo_expenses()
    sel = _in_range(rows, _month_start(2, today), today)
    body = client.get(_preset_url(2, today)).data.decode()

    _assert_filtered(body, rows, sel)
    _assert_preset_active(body, "Last 3 Months")


def test_last_6_months_preset_filters_all_sections(client):
    _login(client)
    today = date.today()
    rows = _demo_expenses()
    sel = _in_range(rows, _month_start(5, today), today)
    body = client.get(_preset_url(5, today)).data.decode()

    _assert_filtered(body, rows, sel)
    _assert_preset_active(body, "Last 6 Months")


# ----------------------------------------------------------------- #
# Custom range                                                      #
# ----------------------------------------------------------------- #

def test_custom_range_filters_all_sections(client):
    _login(client)
    rows = _demo_expenses()
    dates = sorted({r["date"] for r in rows})
    frm = date.fromisoformat(dates[0])
    to = date.fromisoformat(dates[1])
    sel = _in_range(rows, frm, to)
    assert sel and len(sel) < len(rows), "range must split the seeded data"

    body = client.get(f"/profile?date_from={frm.isoformat()}&date_to={to.isoformat()}").data.decode()

    _assert_filtered(body, rows, sel)

    # active state: custom form highlighted, no preset button active
    assert "dash-filter-custom is-active" in body
    assert "dash-filter-preset is-active" not in body

    # tiles and category card show the human range label
    label = _custom_label(frm, to)
    assert f'class="dash-tile-label">{label}<' in body
    assert f'class="dash-card-sub">{label}<' in body
    # the custom form carries the requested dates
    assert f'name="date_from" value="{frm.isoformat()}"' in body
    assert f'name="date_to" value="{to.isoformat()}"' in body


# ----------------------------------------------------------------- #
# Invalid input → silent / visible fallback to unfiltered          #
# ----------------------------------------------------------------- #

def test_reversed_range_flashes_and_falls_back(client):
    _login(client)
    today = date.today()
    url = (f"/profile?date_from={today.isoformat()}"
           f"&date_to={(today - timedelta(days=1)).isoformat()}")
    resp = client.get(url)
    assert resp.status_code == 200
    body = resp.data.decode()
    assert 'class="dash-flash-msg">Start date must be before end date.<' in body
    _assert_unfiltered(body, _demo_expenses())


def test_malformed_dates_silently_fall_back(client):
    _login(client)
    today = date.today()
    first = _month_start(0, today).isoformat()
    for url in (
        f"/profile?date_from=not-a-date&date_to={today.isoformat()}",
        f"/profile?date_from={first}&date_to=2026-13-01",
    ):
        resp = client.get(url)
        assert resp.status_code == 200, f"{url} crashed the route"
        body = resp.data.decode()
        assert "Start date must be before end date." not in body, \
            "malformed dates must fall back silently"
        _assert_unfiltered(body, _demo_expenses())


def test_single_sided_range_falls_back_to_all_time(client):
    """Spec Routes: if either parameter is absent the view is unfiltered."""
    _login(client)
    today = date.today()
    resp = client.get(f"/profile?date_from={_month_start(0, today).isoformat()}")
    assert resp.status_code == 200
    body = resp.data.decode()
    assert "Start date must be before end date." not in body
    _assert_unfiltered(body, _demo_expenses())


# ----------------------------------------------------------------- #
# Empty range                                                       #
# ----------------------------------------------------------------- #

def test_empty_range_shows_zeroes_not_errors(client):
    _login(client)
    rows = _demo_expenses()
    full_total = sum(r["amount"] for r in rows)

    body = client.get("/profile?date_from=2000-01-01&date_to=2000-12-31").data.decode()
    assert "₹0.00" in body, "zero total not shown for empty range"
    assert 'class="dash-tile-meta">0 expenses<' in body
    assert "No spending in this period yet." in body
    assert "No expenses yet — add your first one." in body
    # unfiltered sections survive: the All-time tile still shows the full total
    assert _fmt(full_total) in body
    # custom range active state
    assert "dash-filter-custom is-active" in body
    assert "dash-filter-preset is-active" not in body


# ----------------------------------------------------------------- #
# Currency symbol                                                   #
# ----------------------------------------------------------------- #

def test_rup_symbol_in_filtered_and_unfiltered_views(client):
    _login(client)
    today = date.today()
    unfiltered = client.get("/profile").data.decode()
    filtered = client.get(_preset_url(0, today)).data.decode()
    assert "₹" in unfiltered
    assert "₹" in filtered


# ----------------------------------------------------------------- #
# Per-user isolation                                                #
# ----------------------------------------------------------------- #

def test_filtered_data_is_per_user(client):
    """A second user's filtered view must not leak the demo user's expenses, and vice versa."""
    _login(client)  # demo user
    import database.db as db

    today = date.today()
    url = _preset_url(0, today)
    user_id = db.create_user("Second", "second-user@spendly.com", "secondpw1")
    db.add_expense(user_id, 777.77, "Food", today.isoformat(), "second-user-meal")

    client2 = client.__class__(client.application)
    client2.post("/login", data={"email": "second-user@spendly.com", "password": "secondpw1"})
    body = client2.get(url).data.decode()
    assert "Lunch at cafe" not in body, "demo user's expense leaked into second user's view"
    assert "₹777.77" in body

    demo_body = client.get(url).data.decode()
    assert "second-user-meal" not in demo_body, "second user's expense leaked into demo user's view"
    assert "₹777.77" not in demo_body
