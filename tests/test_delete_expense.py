"""Step 09: delete-expense — delete_expense + the POST
/expenses/<id>/delete route (spec .claude/specs/09-delete-expense.md)."""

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
# Unit tests: delete_expense                                        #
# ----------------------------------------------------------------- #

def test_delete_expense_removes_own_row():
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    n = db.delete_expense(exp["id"], demo_id)
    assert n == 1
    assert db.get_expense_by_id(exp["id"], demo_id) is None


def test_delete_expense_wrong_user_is_noop():
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    original = dict(db.get_expense_by_id(exp["id"], demo_id))
    other_id, _, _ = _second_user()
    n = db.delete_expense(exp["id"], other_id)
    assert n == 0
    assert dict(db.get_expense_by_id(exp["id"], demo_id)) == original


def test_delete_expense_nonexistent_is_noop():
    demo_id = _demo_user_id()
    assert db.delete_expense(999999, demo_id) == 0


# ----------------------------------------------------------------- #
# Access control + method guard                                     #
# ----------------------------------------------------------------- #

def test_delete_requires_auth(client):
    exp_id = _first_expense(_demo_user_id())["id"]
    # POST-only route: an unauthenticated POST must redirect to /login.
    # (GETs to this URL answer 405 before the view runs — checked below.)
    resp = client.post(f"/expenses/{exp_id}/delete")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_get_delete_is_405_and_row_survives(client):
    _login(client)
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    resp = client.get(f"/expenses/{exp['id']}/delete")
    assert resp.status_code == 405
    assert db.get_expense_by_id(exp["id"], demo_id) is not None


# ----------------------------------------------------------------- #
# POST: success + ownership                                         #
# ----------------------------------------------------------------- #

def test_post_delete_own_removes_and_redirects(client):
    _login(client)
    demo_id = _demo_user_id()
    exp = _first_expense(demo_id)
    resp = client.post(f"/expenses/{exp['id']}/delete", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")

    assert db.get_expense_by_id(exp["id"], demo_id) is None
    # gone from the dashboard and its edit page
    body = client.get("/profile").data.decode()
    assert f'href="/expenses/{exp["id"]}/edit"' not in body
    assert client.get(f"/expenses/{exp['id']}/edit").status_code == 404


def test_post_delete_other_users_expense_404(client):
    _login(client)
    other_id, _, _ = _second_user()
    exp_id = db.add_expense(other_id, 5.0, "Food", "2026-12-01", "theirs")
    resp = client.post(f"/expenses/{exp_id}/delete")
    assert resp.status_code == 404
    # the other user's row is untouched
    assert db.get_expense_by_id(exp_id, other_id) is not None


def test_post_delete_nonexistent_404(client):
    _login(client)
    assert client.post("/expenses/999999/delete").status_code == 404


# ----------------------------------------------------------------- #
# Edit page: delete form                                            #
# ----------------------------------------------------------------- #

def test_edit_page_has_separate_delete_form(client):
    _login(client)
    exp = _first_expense(_demo_user_id())
    body = client.get(f"/expenses/{exp['id']}/edit").data.decode()
    # both forms present, each posting to its own action
    assert f'action="/expenses/{exp["id"]}/edit"' in body
    assert f'action="/expenses/{exp["id"]}/delete"' in body
    assert "Save Changes" in body
    assert "Delete expense" in body
    assert body.count("<form") == 2
