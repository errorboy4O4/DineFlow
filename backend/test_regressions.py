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
        tok = self._forge(app, mid, "not-the-server-key-but-just-as-long-0123456789", timedelta(hours=1))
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


class TestOrderValidation:

    def _menu(self, app, stock=1.0):
        from conftest import seed_ingredient, seed_dish
        _, token = seed_table(app, 1)
        iid = seed_ingredient(app, "Potato", "kg", stock, 1)
        did = seed_dish(app, "Aloo", ingredient_ids=[iid], qty_required=0.4)
        return token, did

    def _place(self, client, token, items):
        return client.post("/api/customer/orders/place",
                           json={"table_number": 1, "table_token": token, "items": items})

    def test_duplicate_lines_checked_against_stock_together(self, app, client):
        token, did = self._menu(app, stock=1.0)  # 2 servings fit (0.8), 3 do not (1.2)
        r = self._place(client, token, [{"dish_id": did, "qty": 2}, {"dish_id": did, "qty": 1}])
        assert r.status_code == 400 and "stock" in r.get_json()["error"].lower()

    def test_duplicate_lines_merge_into_one_item(self, app, client):
        token, did = self._menu(app, stock=10.0)
        r = self._place(client, token, [{"dish_id": did, "qty": 1}, {"dish_id": did, "qty": 2}])
        assert r.status_code == 201
        assert [(i["dish_id"], i["qty"]) for i in r.get_json()["batch"]["items"]] == [(did, 3)]

    def test_quantity_cap(self, app, client):
        token, did = self._menu(app, stock=1000.0)
        assert self._place(client, token, [{"dish_id": did, "qty": 51}]).status_code == 400

    def test_one_bad_line_rejects_whole_order(self, app, client):
        token, did = self._menu(app, stock=10.0)
        r = self._place(client, token, [{"dish_id": did, "qty": 1}, {"dish_id": did, "qty": -1}])
        assert r.status_code == 400
        with app.app_context():
            assert Order.query.count() == 0

    @pytest.mark.parametrize("body", ["not json", "[1, 2]", "null"])
    def test_malformed_json_is_400(self, app, client, body):
        r = client.post("/api/customer/orders/place", data=body, content_type="application/json")
        assert r.status_code == 400


class TestManagerValidation:

    @pytest.mark.parametrize("payload", [
        {"name": "Salt", "unit": "kg", "current_quantity": -1},
        {"name": "Salt", "unit": "kg", "purchase_price_per_unit": -5},
        {"name": "Salt", "unit": "kg", "current_quantity": "lots"},
    ])
    def test_ingredient_rejects_bad_numbers(self, app, client, payload):
        seed_manager(app)
        r = client.post("/api/manager/ingredients", headers=auth(login(client)), json=payload)
        assert r.status_code == 400

    def test_dish_rejects_negative_price(self, app, client):
        seed_manager(app)
        r = client.post("/api/manager/dishes", headers=auth(login(client)),
                        json={"name": "Naan", "base_price": 10, "selling_price": -1})
        assert r.status_code == 400

    def test_recipe_quantity_must_be_positive(self, app, client):
        from conftest import seed_ingredient, seed_dish
        seed_manager(app)
        iid = seed_ingredient(app)
        did = seed_dish(app)
        r = client.post(f"/api/manager/dishes/{did}/ingredients", headers=auth(login(client)),
                        json={"ingredient_id": iid, "quantity_required": 0})
        assert r.status_code == 400

    def test_login_with_non_json_body_is_400(self, client):
        r = client.post("/api/manager/login", data="email=x", content_type="text/plain")
        assert r.status_code == 400

    def test_settings_put_keeps_omitted_fields(self, app, client):
        seed_manager(app)
        tok = login(client)
        client.put("/api/manager/settings", headers=auth(tok), json={"address": "MG Road", "gstin": "29ABC"})
        client.put("/api/manager/settings", headers=auth(tok), json={"restaurant_name": "Spice Garden"})
        s = client.get("/api/manager/settings", headers=auth(tok)).get_json()["settings"]
        assert (s["restaurant_name"], s["address"], s["gstin"], s["gst_rate"]) == ("Spice Garden", "MG Road", "29ABC", 5.0)

    def test_gst_rate_bounds(self, app, client):
        seed_manager(app)
        tok = login(client)
        assert client.put("/api/manager/settings", headers=auth(tok), json={"gst_rate": -1}).status_code == 400
        assert client.put("/api/manager/settings", headers=auth(tok), json={"gst_rate": 101}).status_code == 400


class TestBilling:

    def _order_with_pending_batch(self, app):
        from models import OrderBatch
        ids = seed_full_order(app, batch_status="accepted", kitchen_status="queued")  # 1 x 60
        with app.app_context():
            pending = OrderBatch(order_id=ids["order_id"], status="sent")
            db.session.add(pending); db.session.flush()
            db.session.add(OrderItem(order_batch_id=pending.id, dish_id=ids["dish_id"], quantity=5,
                                     unit_price=60, kitchen_status="queued"))
            db.session.get(Order, ids["order_id"]).total_amount = 999  # stale roll-up must not be billed
            db.session.commit()
        return ids

    def test_bill_excludes_unapproved_batches_and_uses_line_items(self, app, client):
        seed_manager(app)
        ids = self._order_with_pending_batch(app)
        b = client.get(f"/api/waiter/bill/{ids['table_number']}").get_json()
        assert b["subtotal"] == 60.0
        assert b["items"] == [{"name": "Test Dish", "qty": 1, "amount": 60.0}]
        assert b["gst"] == 3.0 and b["total"] == 63.0

    def test_zero_percent_gst(self, app, client):
        seed_manager(app)
        tok = login(client)
        assert client.put("/api/manager/settings", headers=auth(tok), json={"gst_rate": 0}).status_code == 200
        assert client.get("/api/manager/settings", headers=auth(tok)).get_json()["settings"]["gst_rate"] == 0
        ids = seed_full_order(app, batch_status="accepted", kitchen_status="queued")
        b = client.get(f"/api/waiter/bill/{ids['table_number']}").get_json()
        assert b["gst"] == 0 and b["total"] == b["subtotal"] == 60.0
        assert b["restaurant"]["gst_rate"] == 0


class TestErrorMessages:

    def test_ai_failure_does_not_leak_exception_text(self, app, client, monkeypatch):
        import routes.customers_route as cr
        def boom(_):
            raise RuntimeError("ANTHROPIC_API_KEY not configured / internal detail")
        monkeypatch.setattr(cr, "generate_custom_dish_recipe", boom)
        _, token = seed_table(app, 1)
        r = client.post("/api/customer/ai/custom-dish", json={
            "table_number": 1, "table_token": token, "category": "Main Course", "prompt": "spicy paneer dish"})
        assert r.status_code == 502
        assert "ANTHROPIC" not in r.get_json()["error"]


class TestAiDishCategory:
    """The customer's request wins over the selected category, and the label must be a real menu category."""

    def _generate(self, app, client, monkeypatch, selected, ai_category):
        import routes.customers_route as cr
        from conftest import seed_ingredient
        _, token = seed_table(app, 1)
        iid = seed_ingredient(app, "Paneer", "g", 1000, 1)
        monkeypatch.setattr(cr, "generate_custom_dish_recipe", lambda payload: {
            "name": "Paneer Curry", "category": ai_category, "description": "Rich curry",
            "ingredients": [{"ingredient_id": iid, "name": "Paneer", "qty": 150, "unit": "g"}],
        })
        monkeypatch.setattr(cr, "generate_custom_dish_steps", lambda dish, ings: {"steps": ["Cook"], "notes": ""})
        r = client.post("/api/customer/ai/custom-dish", json={
            "table_number": 1, "table_token": token, "category": selected, "prompt": "spicy paneer curry"})
        assert r.status_code == 200, r.get_json()
        return r.get_json()["dish"]

    def test_request_category_wins_and_is_reported(self, app, client, monkeypatch):
        d = self._generate(app, client, monkeypatch, "Beverages", "Main Course")
        assert (d["category"], d["requested_category"], d["category_changed"]) == ("Main Course", "Beverages", True)

    def test_unknown_ai_category_falls_back_to_selected(self, app, client, monkeypatch):
        d = self._generate(app, client, monkeypatch, "Beverages", "Soup")
        assert (d["category"], d["category_changed"]) == ("Beverages", False)

    def test_ai_category_spelling_is_normalised(self, app, client, monkeypatch):
        d = self._generate(app, client, monkeypatch, "Desserts", "dessert")
        assert (d["category"], d["category_changed"]) == ("Desserts", False)

    def test_prompt_treats_selected_category_as_hint(self):
        from services.ai_service import _category_rules, MENU_CATEGORIES
        text = _category_rules("Beverages")
        assert "hint" in text and "request comes first" in text
        assert all(c in text for c in MENU_CATEGORIES)


class TestGeminiThinkingLevel:
    """Gemini 3+ thinking tokens count against maxOutputTokens and truncated the JSON replies."""

    def test_gemini3_gets_low_thinking_by_default(self, monkeypatch):
        from services.ai_service import _with_thinking_level
        monkeypatch.delenv("GEMINI_THINKING_LEVEL", raising=False)
        req = {"contents": [], "generationConfig": {"maxOutputTokens": 1200}}
        out = _with_thinking_level(req, "gemini-3.5-flash")
        assert out["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
        assert out["generationConfig"]["maxOutputTokens"] == 1200
        assert "thinkingConfig" not in req["generationConfig"]  # caller's dict untouched

    def test_older_models_and_explicit_config_left_alone(self):
        from services.ai_service import _with_thinking_level
        req = {"generationConfig": {"maxOutputTokens": 900}}
        assert _with_thinking_level(req, "gemini-2.5-flash") is req
        explicit = {"generationConfig": {"thinkingConfig": {"thinkingLevel": "high"}}}
        assert _with_thinking_level(explicit, "gemini-3.5-flash") is explicit


class _FakeResponse:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload

    def json(self):
        return self._payload


class TestAiFallback:
    """If one model or provider is out of quota or down, the next one answers without waiting."""

    @pytest.fixture(autouse=True)
    def _env(self, monkeypatch):
        import services.ai_service as ai
        monkeypatch.setattr(ai.time, "sleep", lambda s: None)
        monkeypatch.setenv("AI_PROVIDER", "gemini")
        monkeypatch.setenv("GOOGLE_GEMINI_API_KEY", "test-gemini-key-0123456789")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key-0123456789")
        monkeypatch.setenv("GEMINI_MODEL", "g-primary")
        monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "g-backup")
        monkeypatch.setenv("CLAUDE_MODEL", "c-primary")
        monkeypatch.setenv("CLAUDE_FALLBACK_MODELS", "")
        self.calls = []
        return ai

    def _route(self, monkeypatch, replies):
        """replies: {model_name: (status, payload)}; records every model called."""
        import services.ai_service as ai

        def fake_post(url, headers=None, json=None, timeout=None):
            model = (json or {}).get("model") or url.split("/models/")[1].split(":")[0]
            self.calls.append(model)
            assert "key=" not in url  # keys travel in headers only
            return _FakeResponse(*replies[model])
        monkeypatch.setattr(ai.requests, "post", fake_post)

    @staticmethod
    def _gemini_ok(text):
        return (200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]})

    def test_quota_moves_to_next_model_without_retrying(self, monkeypatch):
        import services.ai_service as ai
        self._route(monkeypatch, {
            "g-primary": (429, {"error": {"message": "You exceeded your current quota"}}),
            "g-backup": self._gemini_ok('{"ok": true}'),
        })
        data, used = ai._gemini_generate_content({"contents": []}, api_key="k", primary_model="g-primary")
        assert used == "g-backup"
        assert self.calls == ["g-primary", "g-backup"]

    def test_all_gemini_models_down_falls_back_to_claude(self, monkeypatch):
        import services.ai_service as ai
        steps = '{"steps": ["Heat oil", "Add onion", "Add paneer", "Simmer", "Serve"], "notes": ""}'
        self._route(monkeypatch, {
            "g-primary": (429, {"error": {"message": "quota"}}),
            "g-backup": (503, {"error": {"message": "The model is overloaded"}}),
            "c-primary": (200, {"content": [{"type": "text", "text": steps}]}),
        })
        out = ai.generate_custom_dish_steps({"name": "Curry"}, [{"name": "Paneer", "qty": 100, "unit": "g"}])
        assert len(out["steps"]) == 5
        assert self.calls == ["g-primary", "g-backup", "g-backup", "c-primary"]  # overloaded: one retry

    def test_placeholder_key_is_not_used_for_fallback(self, monkeypatch):
        import services.ai_service as ai
        monkeypatch.setenv("ANTHROPIC_API_KEY", "your-anthropic-api-key")
        assert ai.ai_provider_chain() == ["gemini"]
        monkeypatch.setenv("ANTHROPIC_API_KEY", "")
        monkeypatch.setenv("AI_PROVIDER", "anthropic")
        assert ai.ai_provider_chain() == ["gemini"]

    def test_both_keys_gives_both_providers_primary_first(self, monkeypatch):
        import services.ai_service as ai
        assert ai.ai_provider_chain() == ["gemini", "anthropic"]
        monkeypatch.setenv("AI_PROVIDER", "anthropic")
        assert ai.ai_provider_chain() == ["anthropic", "gemini"]

    def test_bad_key_does_not_burn_other_models(self, monkeypatch):
        import services.ai_service as ai
        self._route(monkeypatch, {"g-primary": (400, {"error": {"message": "API key not valid"}}),
                                  "g-backup": self._gemini_ok("{}")})
        with pytest.raises(RuntimeError):
            ai._gemini_generate_content({"contents": []}, api_key="k", primary_model="g-primary")
        assert self.calls == ["g-primary"]


class TestCustomerGstRate:
    """The customer cart estimates tax with the restaurant's real GST rate, sent with the menu."""

    def test_menu_reports_default_and_configured_gst(self, app, client):
        seed_manager(app)
        assert client.get("/api/customer/menu").get_json()["gst_rate"] == 5.0
        tok = login(client)
        assert client.put("/api/manager/settings", headers=auth(tok), json={"gst_rate": 0}).status_code == 200
        assert client.get("/api/customer/menu").get_json()["gst_rate"] == 0
