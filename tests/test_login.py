"""End-to-end verification for the Step 03 login/logout feature."""

import importlib
import re
import uuid

import pytest


@pytest.fixture
def client():
    import app as app_module

    importlib.reload(app_module)
    return app_module.app.test_client()


def _input_tag(body, input_id):
    m = re.search(r'<input[^>]*id="' + input_id + r'"[^>]*>', body, flags=re.DOTALL)
    return re.sub(r"\s+", " ", m.group(0)) if m else ""


def test_get_login_renders_form(client):
    resp = client.get("/login")
    assert resp.status_code == 200
    body = resp.data.decode()
    assert 'name="email"' in body
    assert 'name="password"' in body
    assert 'method="POST"' in body


def test_login_with_demo_account_sets_session(client):
    resp = client.post(
        "/login",
        data={"email": "demo@spendly.com", "password": "demo123"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    with client.session_transaction() as sess:
        assert sess.get("user_id") == 1
        assert sess.get("name") == "Demo User"


def test_login_wrong_password_re_renders(client):
    resp = client.post("/login", data={"email": "demo@spendly.com", "password": "wrongpass"}, follow_redirects=False)
    assert resp.status_code == 200
    assert b"Invalid email or password." in resp.data
    with client.session_transaction() as sess:
        assert "user_id" not in sess
    # email preserved, password never echoed
    body = resp.data.decode()
    assert 'value="demo@spendly.com"' in _input_tag(body, "email")
    assert "value=" not in _input_tag(body, "password")


def test_login_unknown_email_re_renders(client):
    email = f"nobody-{uuid.uuid4().hex[:8]}@spendly.com"
    resp = client.post("/login", data={"email": email, "password": "whatever123"})
    assert resp.status_code == 200
    assert b"Invalid email or password." in resp.data
    with client.session_transaction() as sess:
        assert "user_id" not in sess


def test_login_empty_fields_re_renders(client):
    resp = client.post("/login", data={"email": "", "password": ""})
    assert resp.status_code == 200
    assert b"Please enter your email and password." in resp.data


def test_get_login_while_logged_in_redirects_to_profile(client):
    client.post("/login", data={"email": "demo@spendly.com", "password": "demo123"})
    resp = client.get("/login")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/profile")


def test_logout_clears_session(client):
    client.post("/login", data={"email": "demo@spendly.com", "password": "demo123"})
    with client.session_transaction() as sess:
        assert sess.get("user_id") == 1

    resp = client.get("/logout", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")

    with client.session_transaction() as sess:
        assert "user_id" not in sess
