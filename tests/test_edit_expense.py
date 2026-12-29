"""Step 08: edit-expense — get_expense_by_id / update_expense + the
/expenses/<id>/edit route (spec .claude/specs/08-edit-expense.md)."""

import importlib

import pytest

import database.db as db


@pytest.fixture
def client():
    import app as app_module

    importlib.reload(app_module)
    return app_module.app.test_client()


def _demo_user_id():
    row = db.authenticate_user("demo@spendly.com", "demo123")
    assert row is not None, "seeded demo user missing"
    return row["id"]


def _second_user():
    user_id = db.create_user("Second", "second@spendly.com", "secondpw1")
    return user_id, "second@spendly.com", "secondpw1"


def _first_expense(user_id):
    """Earliest expense for a user (seeded demo user's, by id order)."""
    conn = db.get_db()
    try:
        return conn.execute(
            "SELECT * FROM expenses WHERE user_id = ? ORDER BY id LIMIT 1",
            (user_id,)).fetchone()
    finally:
        conn.close()


def _login(client, email="demo@spendly.com", password="demo123"):
    resp = client.post("/login", data={"email": email, "password": password})
    assert resp.status_code == 302, f"login failed: {resp.status_code}"


# ----------------------------------------------------------------- #
# Unit tests: get_expense_by_id / update_expense                    #
# ----------------------------------------------------------------- #

def test_get_expense_by_id_returns_own_row():
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    row = db.get_expense_by_id(exp["id"], demo_id)
    assert row is not None
    assert row["id"] == exp["id"]
    assert row["user_id"] == demo_id


def test_get_expense_by_id_wrong_user_returns_none():
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    other_id, _, _ = _second_user()
    assert db.get_expense_by_id(exp["id"], other_id) is None


def test_get_expense_by_id_nonexistent_returns_none():
    demo_id = _demo_user_id()
    assert db.get_expense_by_id(999999, demo_id) is None


def test_update_expense_updates_own_row():
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    n = db.update_expense(exp["id"], demo_id, 99.0, "Shopping", "2026-12-01", "edited")
    assert n == 1
    row = db.get_expense_by_id(exp["id"], demo_id)
    assert row["amount"] == 99.0
    assert row["category"] == "Shopping"
    assert row["date"] == "2026-12-01"
    assert row["description"] == "edited"


def test_update_expense_wrong_user_is_noop():
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    original = dict(db.get_expense_by_id(exp["id"], demo_id))
    other_id, _, _ = _second_user()
    n = db.update_expense(exp["id"], other_id, 5.0, "Food", "2026-12-01", None)
    assert n == 0
    assert dict(db.get_expense_by_id(exp["id"], demo_id)) == original


# ----------------------------------------------------------------- #
# Access control                                                    #
# ----------------------------------------------------------------- #

def test_edit_requires_auth(client):
    exp_id = _first_expense(_demo_user_id())["id"]
    for method in (client.get, client.post):
        resp = method(f"/expenses/{exp_id}/edit")
        assert resp.status_code == 302
        assert resp.headers["Location"].endswith("/login")


# ----------------------------------------------------------------- #
# GET: 404 + pre-filled form                                        #
# ----------------------------------------------------------------- #

def test_get_other_users_expense_404(client):
    _login(client)
    other_id, _, _ = _second_user()
    exp_id = db.add_expense(other_id, 5.0, "Food", "2026-12-01", "theirs")
    assert client.get(f"/expenses/{exp_id}/edit").status_code == 404


def test_get_nonexistent_expense_404(client):
    _login(client)
    assert client.get("/expenses/999999/edit").status_code == 404


def test_get_own_expense_prefilled_form(client):
    _login(client)
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    resp = client.get(f"/expenses/{exp['id']}/edit")
    assert resp.status_code == 200
    body = resp.data.decode()
    assert f'value="{exp["amount"]}"' in body
    # the current category option is the pre-selected one
    assert f'<option value="{exp["category"]}" selected>' in body
    assert f'value="{exp["date"]}"' in body
    if exp["description"]:
        assert f'value="{exp["description"]}"' in body
    # form posts back to the same edit URL
    assert f'action="/expenses/{exp["id"]}/edit"' in body


# ----------------------------------------------------------------- #
# POST: ownership + validation + success                            #
# ----------------------------------------------------------------- #

def test_post_valid_redirects_and_updates(client):
    _login(client)
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    resp = client.post(
        f"/expenses/{exp['id']}/edit",
        data={"amount": "99.5", "category": "Other",
              "date": "2026-12-01", "description": "edited"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")

    updated = db.get_expense_by_id(exp["id"], demo_id)
    assert updated["amount"] == 99.5
    assert updated["category"] == "Other"
    assert updated["date"] == "2026-12-01"
    assert updated["description"] == "edited"


def test_post_blank_description_stored_null(client):
    _login(client)
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    resp = client.post(
        f"/expenses/{exp['id']}/edit",
        data={"amount": "10", "category": "Food", "date": "2026-12-01"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert db.get_expense_by_id(exp["id"], demo_id)["description"] is None


def test_post_other_users_expense_404(client):
    _login(client)
    other_id, _, _ = _second_user()
    exp_id = db.add_expense(other_id, 5.0, "Food", "2026-12-01", "theirs")
    resp = client.post(f"/expenses/{exp_id}/edit",
                       data={"amount": "10", "category": "Food", "date": "2026-12-01"})
    assert resp.status_code == 404
    # the other user's row is untouched
    assert db.get_expense_by_id(exp_id, other_id)["amount"] == 5.0


def test_post_bad_amount_re_renders_with_submitted_values(client):
    _login(client)
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    for bad in ["", "0", "-5", "abc"]:  # missing, zero, negative, non-numeric
        resp = client.post(
            f"/expenses/{exp['id']}/edit",
            data={"amount": bad, "category": "Food", "date": "2026-12-01",
                  "description": "kept"},
        )
        assert resp.status_code == 200, f"amount={bad!r} should re-render"
        assert b"Amount must be a number greater than 0." in resp.data
        # submitted (not original) values are re-populated
        assert b'value="kept"' in resp.data


def test_post_invalid_category_re_renders(client):
    _login(client)
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    resp = client.post(
        f"/expenses/{exp['id']}/edit",
        data={"amount": "10", "category": "Vehicles", "date": "2026-12-01"},
    )
    assert resp.status_code == 200
    assert b"Please choose a valid category." in resp.data


def test_post_invalid_date_re_renders(client):
    _login(client)
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    resp = client.post(
        f"/expenses/{exp['id']}/edit",
        data={"amount": "10", "category": "Food", "date": "2026-13-01"},
    )
    assert resp.status_code == 200
    assert b"Please choose a valid date." in resp.data


# ----------------------------------------------------------------- #
# Profile: edit link per transaction row                            #
# ----------------------------------------------------------------- #

def test_profile_shows_edit_links(client):
    _login(client)
    exp = _first_expense(_demo_user_id())
    body = client.get("/profile").data.decode()
    assert f'href="/expenses/{exp["id"]}/edit"' in body
