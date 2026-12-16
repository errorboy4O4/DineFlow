"""Regression tests for the 2026-12 audit fixes (uses fixtures from conftest.py)."""

import pytest

from conftest import seed_table, seed_full_order, seed_manager, login, auth
from models import db, Order, OrderItem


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


class TestKitchenStateGuards:

    def test_chef_cannot_finish_unapproved_item(self, app, client):
        ids = seed_full_order(app, batch_status="sent", kitchen_status="queued")
        r = client.post(f"/api/chef/items/{ids['item_id']}/done")
        assert r.status_code == 409
        with app.app_context():
            assert db.session.get(OrderItem, ids["item_id"]).kitchen_status == "queued"

    def test_chef_cannot_regress_delivered_item(self, app, client):
        ids = seed_full_order(app, batch_status="ready", kitchen_status="delivered")
        r = client.post(f"/api/chef/items/{ids['item_id']}/done")
        assert r.status_code == 409
        with app.app_context():
            assert db.session.get(OrderItem, ids["item_id"]).kitchen_status == "delivered"

    @pytest.mark.parametrize("batch_status,kitchen_status", [
        ("sent", "queued"),
        ("accepted", "queued"),
    ])
    def test_waiter_cannot_deliver_unfinished_item(self, app, client, batch_status, kitchen_status):
        ids = seed_full_order(app, batch_status=batch_status, kitchen_status=kitchen_status)
        r = client.post(f"/api/waiter/items/{ids['item_id']}/deliver")
        assert r.status_code == 409
        with app.app_context():
            assert db.session.get(OrderItem, ids["item_id"]).kitchen_status == kitchen_status

    def test_table_cannot_close_after_rejected_deliver_of_unapproved_item(self, app, client):
        ids = seed_full_order(app, batch_status="sent", kitchen_status="queued")
        client.post(f"/api/waiter/items/{ids['item_id']}/deliver")
        r = client.post(f"/api/waiter/tables/{ids['table_number']}/close", json={})
        assert r.status_code == 400
        with app.app_context():
            assert db.session.get(Order, ids["order_id"]).status == "open"

    def test_happy_path_still_works(self, app, client):
        ids = seed_full_order(app, batch_status="accepted", kitchen_status="queued")
        assert client.post(f"/api/chef/items/{ids['item_id']}/done").get_json()["batch_status"] == "ready"
        assert client.post(f"/api/waiter/items/{ids['item_id']}/deliver").get_json()["batch_status"] == "delivered"
        assert client.post(f"/api/waiter/tables/{ids['table_number']}/close", json={}).status_code == 200


class TestStaffAuth:

    def test_chef_and_waiter_require_token_outside_demo(self, prod_mode, client):
        for url in ("/api/chef/queue", "/api/waiter/tables/status", "/api/waiter/orders/ready-items"):
            r = client.get(url)
            assert r.status_code == 401, url
            assert r.get_json()["code"] == "STAFF_AUTH"

    def test_role_tokens_are_not_interchangeable(self, prod_mode, client):
        seed_manager(prod_mode)
        tokens = client.get("/api/manager/staff-access", headers=auth(login(client))).get_json()
        assert client.get("/api/chef/queue", headers={"X-Staff-Token": tokens["chef_token"]}).status_code == 200
        assert client.get("/api/waiter/tables/status", headers={"X-Staff-Token": tokens["waiter_token"]}).status_code == 200
        assert client.get("/api/chef/queue", headers={"X-Staff-Token": tokens["waiter_token"]}).status_code == 401
        assert client.get("/api/waiter/tables/status", headers={"X-Staff-Token": tokens["chef_token"]}).status_code == 401

    def test_manager_session_can_use_staff_endpoints(self, prod_mode, client):
        seed_manager(prod_mode)
        r = client.get("/api/waiter/tables/status", headers=auth(login(client)))
        assert r.status_code == 200

    def test_staff_access_requires_manager(self, client):
        assert client.get("/api/manager/staff-access").status_code == 401
