"""End-to-end verification for the Analytics placeholder (Coming Soon page)."""

import importlib
import re

import pytest


@pytest.fixture
def client():
    import app as app_module

    importlib.reload(app_module)
    return app_module.app.test_client()


def _nav_analytics_link(body):
    m = re.search(r'<a[^>]*href="/analytics"[^>]*>', body)
    return re.sub(r"\s+", " ", m.group(0)) if m else ""


def test_analytics_requires_login(client):
    resp = client.get("/analytics", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_analytics_renders_coming_soon_when_logged_in(client):
    client.post("/login", data={"email": "demo@spendly.com", "password": "demo123"})
    resp = client.get("/analytics")
    assert resp.status_code == 200
    body = resp.data.decode()
    assert "Coming soon" in body
    # heading is "This feature is on<br><em>the way</em>"
    assert "This feature is on" in body
    assert "the way" in body
    assert "Back to dashboard" in body
    assert "Planned for Analytics" in body
    # page reuses the Spendly brand (not "Expense tracker")
    assert "Spendly" in body
    assert "Expense tracker" not in body
    assert _nav_analytics_link(body)


def test_analytics_keeps_standard_footer(client):
    client.post("/login", data={"email": "demo@spendly.com", "password": "demo123"})
    body = client.get("/analytics").data.decode()
    assert 'class="footer"' in body
    assert "Track every rupee. Own your finances." in body


def test_analytics_nav_item_hidden_when_logged_out(client):
    body = client.get("/").data.decode()
    assert "/analytics" not in body


def test_analytics_nav_active_on_analytics_page(client):
    client.post("/login", data={"email": "demo@spendly.com", "password": "demo123"})
    body = client.get("/analytics").data.decode()
    assert _nav_analytics_link(body).count("nav-link-active") == 1


def test_dashboard_nav_not_active_on_analytics_page(client):
    client.post("/login", data={"email": "demo@spendly.com", "password": "demo123"})
    body = client.get("/analytics").data.decode()
    m = re.search(r'<a[^>]*href="/profile"[^>]*>', body)
    assert m is not None
    assert "nav-link-active" not in m.group(0)
