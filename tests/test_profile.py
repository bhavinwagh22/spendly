"""End-to-end verification for Step 04: dashboard + add-expense."""

import importlib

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
# Access control                                                    #
# ----------------------------------------------------------------- #

def test_profile_requires_auth(client):
    resp = client.get("/profile")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_add_expense_requires_auth(client):
    assert client.get("/expenses/add").status_code == 302
    assert client.post("/expenses/add", data={}).status_code == 302


def test_login_now_lands_on_real_dashboard(client):
    """The original complaint: post-login redirect must NOT show placeholder text."""
    _login(client)
    body = client.get("/profile").data.decode()
    assert "coming in Step 4" not in body
    assert "coming in Step 7" not in body
    assert "Welcome back" in body


# ----------------------------------------------------------------- #
# Dashboard content (demo user has 8 seeded expenses this month)    #
# ----------------------------------------------------------------- #

def test_dashboard_shows_stats_categories_recent(client):
    _login(client)
    body = client.get("/profile").data.decode()

    # stat tiles
    assert "This month" in body
    assert "All time" in body

    # all 7 categories present in the breakdown
    for cat in ["Food", "Transport", "Bills", "Health",
                "Entertainment", "Shopping", "Other"]:
        assert cat in body

    # recent transactions include seeded data
    assert "Lunch at cafe" in body
    assert "Groceries" in body

    # 6-month trend: 6 month labels
    import calendar
    from datetime import date
    today = date.today()
    for offset in range(6):
        y, m = divmod(today.year * 12 + (today.month - 1) - offset, 12)
        assert calendar.month_abbr[m] in body


# ----------------------------------------------------------------- #
# Add-expense flow                                                  #
# ----------------------------------------------------------------- #

def test_add_expense_creates_row(client):
    _login(client)
    import uuid
    from datetime import date
    desc = f"live-test-{uuid.uuid4().hex[:6]}"
    # Today's date ties with / beats the newest seeded expense, so the new
    # row (highest id) surfaces in the "latest 8" list.
    resp = client.post(
        "/expenses/add",
        data={"amount": "99.5", "category": "Other",
              "date": date.today().isoformat(), "description": desc},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")

    body = client.get("/profile").data.decode()
    assert desc in body, "new expense not visible on dashboard"


def test_add_expense_invalid_amount_re_renders(client):
    _login(client)
    for bad in ["0", "-5", "abc"]:
        resp = client.post(
            "/expenses/add",
            data={"amount": bad, "category": "Food", "date": "2026-12-01"},
        )
        assert resp.status_code == 200, f"amount={bad!r} should re-render"
        assert b"Amount must be a number greater than 0." in resp.data


def test_add_expense_invalid_category_re_renders(client):
    _login(client)
    resp = client.post(
        "/expenses/add",
        data={"amount": "10", "category": "Vehicles", "date": "2026-12-01"},
    )
    assert resp.status_code == 200
    assert b"Please choose a valid category." in resp.data


def test_add_expense_invalid_date_re_renders(client):
    _login(client)
    resp = client.post(
        "/expenses/add",
        data={"amount": "10", "category": "Food", "date": "2026-13-01"},
    )
    assert resp.status_code == 200
    assert b"Please choose a valid date." in resp.data


def test_expense_data_is_per_user(client):
    """A second user's dashboard must not show the demo user's expenses."""
    _login(client)  # demo user
    import database.db as db

    email = "second-user@spendly.com"
    user_id = db.create_user("Second", email, "secondpw1")

    # log in as second user in a fresh client
    client2 = client.__class__(client.application)
    client2.post("/login", data={"email": email, "password": "secondpw1"})
    body = client2.get("/profile").data.decode()

    assert "Lunch at cafe" not in body, "saw another user's expense!"
    assert "No expenses yet" in body


def test_dashboard_navigation_links(client):
    _login(client)
    body = client.get("/profile").data.decode()
    assert 'href="/expenses/add"' in body
    # nav shows Dashboard + Add expense links when logged in
    assert "Dashboard" in body
    assert "Add expense" in body
