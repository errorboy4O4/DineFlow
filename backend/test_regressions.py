"""Regression tests for the 2026-12 audit fixes (uses fixtures from conftest.py)."""

import pytest

from conftest import seed_table


@pytest.fixture()
def prod_mode(app, monkeypatch):
    monkeypatch.setitem(app.config, "DEMO_MODE", False)
    return app


class TestTableTokenExposure:

    def test_public_table_list_has_no_tokens(self, app, client):
        seed_table(app, 1)
        r = client.get("/api/customer/tables")
        assert r.status_code == 200
        assert all("table_token" not in t for t in r.get_json()["tables"])

    def test_join_requires_demo_mode(self, prod_mode, client):
        seed_table(prod_mode, 1)
        r = client.post("/api/customer/tables/1/join")
        assert r.status_code == 403
        assert r.get_json()["code"] == "QR_REQUIRED"

    def test_join_in_demo_mode_returns_working_token(self, app, client):
        _, token = seed_table(app, 1)
        r = client.post("/api/customer/tables/1/join")
        assert r.status_code == 200
        assert r.get_json()["table_token"] == token
        r2 = client.get(f"/api/customer/orders/active?table_number=1&table_token={token}")
        assert r2.status_code == 200

    def test_join_unknown_table(self, app, client):
        r = client.post("/api/customer/tables/42/join")
        assert r.status_code == 404
