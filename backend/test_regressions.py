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


def _sent_batch(app, lines):
    """lines: [(dish_id, qty)] -> batch_id of a new 'sent' batch on table 1."""
    from models import OrderBatch, RestaurantTable
    with app.app_context():
        t = RestaurantTable.query.filter_by(table_number=1).first()
        o = Order(table_id=t.id, status="open", total_amount=0)
        db.session.add(o); db.session.flush()
        b = OrderBatch(order_id=o.id, status="sent")
        db.session.add(b); db.session.flush()
        for did, qty in lines:
            db.session.add(OrderItem(order_batch_id=b.id, dish_id=did, quantity=qty,
                                     unit_price=10, kitchen_status="queued"))
        db.session.commit()
        return b.id


def _qty(app, iid):
    from models import Ingredient
    with app.app_context():
        return db.session.get(Ingredient, iid).current_quantity


class TestInventoryApproval:

    def test_failed_approval_leaves_no_pending_deduction(self, app):
        from conftest import seed_ingredient, seed_dish
        from services.order_service import approve_order_batch
        seed_table(app, 1)
        plenty = seed_ingredient(app, "Rice", "kg", 10, 1)
        scarce = seed_ingredient(app, "Saffron", "g", 1, 1)
        did = seed_dish(app, "Biryani", ingredient_ids=[plenty], qty_required=1)
        did2 = seed_dish(app, "Kesar Kheer", ingredient_ids=[scarce], qty_required=5)
        bid = _sent_batch(app, [(did, 1), (did2, 1)])
        with app.app_context():
            ok, msg = approve_order_batch(bid)
            assert ok is False and "stock" in msg.lower()
            db.session.commit()  # any later commit in the same session must not persist a partial deduction
        assert _qty(app, plenty) == 10
        assert _qty(app, scarce) == 1

    def test_shared_ingredient_is_checked_in_aggregate(self, app, client):
        from conftest import seed_ingredient, seed_dish
        seed_manager(app)
        tok = login(client)
        seed_table(app, 1)
        oil = seed_ingredient(app, "Oil", "l", 1.5, 1)
        a = seed_dish(app, "Fries", ingredient_ids=[oil], qty_required=1)
        b = seed_dish(app, "Pakora", ingredient_ids=[oil], qty_required=1)
        bid = _sent_batch(app, [(a, 1), (b, 1)])
        r = client.patch(f"/api/manager/orders/{bid}/approve", headers=auth(tok))
        assert r.status_code == 400
        assert _qty(app, oil) == 1.5

    def test_reapprove_does_not_deduct_twice(self, app, client):
        seed_manager(app)
        tok = login(client)
        ids = seed_full_order(app, batch_status="sent")
        before = _qty(app, ids["ingredient_id"])
        assert client.patch(f"/api/manager/orders/{ids['batch_id']}/approve", headers=auth(tok)).status_code == 200
        after_first = _qty(app, ids["ingredient_id"])
        assert client.patch(f"/api/manager/orders/{ids['batch_id']}/approve", headers=auth(tok)).status_code == 400
        assert _qty(app, ids["ingredient_id"]) == after_first < before


class TestManagerJwt:

    def _forge(self, app, manager_id, key, exp_delta):
        import jwt
        from datetime import datetime, timezone
        from services.auth_service import active_sessions
        now = datetime.now(timezone.utc)
        token = jwt.encode({"manager_id": manager_id, "iat": now, "exp": now + exp_delta}, key, algorithm="HS256")
        active_sessions[token] = manager_id
        return token

    def test_valid_token_works(self, app, client):
        seed_manager(app)
        assert client.get("/api/manager/settings", headers=auth(login(client))).status_code == 200

    def test_bearer_prefix_accepted(self, app, client):
        seed_manager(app)
        tok = login(client)
        assert client.get("/api/manager/settings", headers={"Authorization": f"Bearer {tok}"}).status_code == 200

    def test_expired_token_rejected_even_if_registered(self, app, client):
        from datetime import timedelta
        mid = seed_manager(app)
        tok = self._forge(app, mid, app.config["SECRET_KEY"], timedelta(seconds=-5))
        assert client.get("/api/manager/settings", headers=auth(tok)).status_code == 401

    def test_wrong_signature_rejected_even_if_registered(self, app, client):
        from datetime import timedelta
        mid = seed_manager(app)
        tok = self._forge(app, mid, "not-the-server-key", timedelta(hours=1))
        assert client.get("/api/manager/settings", headers=auth(tok)).status_code == 401

    def test_logout_revokes_token(self, app, client):
        seed_manager(app)
        tok = login(client)
        assert client.post("/api/manager/logout", headers=auth(tok)).status_code == 200
        assert client.get("/api/manager/settings", headers=auth(tok)).status_code == 401


class TestAnalyticsBasis:

    def test_avg_order_value_uses_same_basis_as_revenue_total(self, app, client):
        from datetime import datetime
        seed_manager(app)  # gst_rate 5
        tok = login(client)
        for n, amount in ((1, 100.0), (2, 300.0)):
            ids = seed_full_order(app, table_number=n, dish_name=f"D{n}", batch_status="delivered", kitchen_status="delivered")
            with app.app_context():
                o = db.session.get(Order, ids["order_id"])
                o.total_amount = amount
                o.status = "closed"
                o.closed_at = datetime.now()
                db.session.commit()
        s = client.get("/api/manager/analytics", headers=auth(tok)).get_json()["summary"]
        assert s["revenue_total"] == 420.0
        assert s["avg_order_value"] == 210.0
