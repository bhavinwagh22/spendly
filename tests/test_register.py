"""End-to-end verification for the Step 02 registration feature."""

import importlib
import re
import uuid

import pytest


@pytest.fixture
def client():
    import app as app_module

    # Reload so app-level imports (like the db module) stay consistent.
    importlib.reload(app_module)
    return app_module.app.test_client()


@pytest.fixture
def db_path():
    from database.db import DB_PATH

    return DB_PATH


def _email():
    return f"user-{uuid.uuid4().hex[:8]}@spendly.com"


def _input_tag(body, input_id):
    """Return the raw <input ...> element with the given id (with quotes normalized)."""
    import re as _re
    m = _re.search(r'<input[^>]*id="' + input_id + r'"[^>]*>', body, flags=_re.DOTALL)
    return _re.sub(r"\s+", " ", m.group(0)) if m else ""


def test_get_register_renders_form(client):
    resp = client.get("/register")
    assert resp.status_code == 200
    html = resp.data.decode()
    assert 'name="name"' in html
    assert 'name="email"' in html
    assert 'name="password"' in html
    assert 'name="confirm_password"' in html


def test_valid_registration_redirects_to_login(client):
    email = _email()
    resp = client.post(
        "/register",
        data={"name": "Test User", "email": email, "password": "secret123", "confirm_password": "secret123"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")

    # A real row was created.
    from database.db import get_db

    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    finally:
        conn.close()
    assert row is not None


def test_password_is_hashed_not_plaintext(client, db_path):
    email = _email()
    password = "hunter2secret"
    client.post(
        "/register",
        data={"name": "Hash User", "email": email, "password": password, "confirm_password": password},
    )

    from database.db import get_db
    from werkzeug.security import check_password_hash

    conn = get_db()
    try:
        row = conn.execute("SELECT password_hash FROM users WHERE email = ?", (email,)).fetchone()
    finally:
        conn.close()

    assert row is not None
    stored = row["password_hash"]
    assert password not in stored, "plaintext password stored!"
    # Werkzeug hashes look like "<method>:<params>$<salt>$<digest>".
    assert stored.count("$") >= 1, "not a werkzeug password hash"
    # Round-trip: the stored hash must verify against the original password.
    assert check_password_hash(stored, password), "stored hash did not round-trip"


def test_duplicate_email_is_rejected(client, db_path):
    email = _email()
    payload = {"name": "First", "email": email, "password": "pass1234", "confirm_password": "pass1234"}

    first = client.post("/register", data=payload)
    assert first.status_code == 302, f"expected 302, got {first.status_code}"

    second = client.post("/register", data=payload)
    assert second.status_code == 200, "duplicate should re-render the form, not redirect"
    assert b"Email already registered" in second.data
    body = second.data.decode()
    # name/email preserved on re-render
    assert f'value="{email}"' in _input_tag(body, "email")
    assert 'value="First"' in _input_tag(body, "name")
    # No password value leaked
    assert "value=" not in _input_tag(body, "password")
    assert "value=" not in _input_tag(body, "confirm_password")


def test_mismatched_passwords_re_render(client):
    email = _email()
    resp = client.post(
        "/register",
        data={"name": "M User", "email": email, "password": "abc12345", "confirm_password": "xyz99999"},
    )
    assert resp.status_code == 200
    assert b"Passwords do not match" in resp.data
    # No user created for that email.
    from database.db import get_db

    conn = get_db()
    try:
        row = conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone()
    finally:
        conn.close()
    assert row is None, "user should not exist on mismatch"


def test_empty_fields_re_render(client):
    resp = client.post("/register", data={"name": "", "email": "x@y.com", "password": "12345678", "confirm_password": "12345678"})
    assert resp.status_code == 200
    assert b"Please fill in all fields" in resp.data
    body = resp.data.decode()
    # Email preserved
    assert 'value="x@y.com"' in _input_tag(body, "email")
    # No password value preserved
    assert "value=" not in _input_tag(body, "password")
    assert "value=" not in _input_tag(body, "confirm_password")


def test_password_value_never_preserved(client):
    """Even on a failed POST, password fields must not carry a value attribute."""
    resp = client.post(
        "/register",
        data={"name": "A", "email": "b@c.com", "password": "secretval", "confirm_password": "wrongval"},
    )
    body = resp.data.decode()
    assert 'name="password"' in body
    assert 'name="confirm_password"' in body
    assert 'value="secretval"' not in body
    assert 'value="wrongval"' not in body
