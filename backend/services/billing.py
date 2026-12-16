from models import Manager

DEFAULT_GST_RATE = 5.0
DEFAULT_CUSTOM_MARGIN = 30.0

# Batches still awaiting manager approval ('sent') are not billable.
BILLABLE_BATCH_STATUSES = ("accepted", "ready", "delivered")


def _or_default(value, default):
    # 0 is a valid setting (e.g. 0% GST), so only None/blank falls back to the default.
    return float(default) if value is None or str(value).strip() == "" else float(value)


def gst_rate(manager=None) -> float:
    m = manager or Manager.query.first()
    return _or_default(getattr(m, "gst_rate", None) if m else None, DEFAULT_GST_RATE)


def custom_margin(manager=None) -> float:
    m = manager or Manager.query.first()
    return _or_default(getattr(m, "custom_dish_profit_margin", None) if m else None, DEFAULT_CUSTOM_MARGIN)


def restaurant_meta(manager=None, include_email=True):
    m = manager or Manager.query.first()
    meta = {
        "restaurant_name": (getattr(m, "restaurant_name", None) or "DineFlow Kitchen"),
        "address": (getattr(m, "address", None) or ""),
        "gstin": (getattr(m, "gstin", None) or ""),
        "phone_number": (getattr(m, "phone_number", None) or ""),
        "gst_rate": gst_rate(m),
        "bill_terms": (getattr(m, "bill_terms", None) or ""),
        "qr_image_path": (getattr(m, "qr_image_path", None) or ""),
        "show_restaurant_name": bool(getattr(m, "bill_show_restaurant_name", True)) if m else True,
        "show_address": bool(getattr(m, "bill_show_address", True)) if m else True,
        "show_gstin": bool(getattr(m, "bill_show_gstin", True)) if m else True,
        "show_phone": bool(getattr(m, "bill_show_phone", True)) if m else True,
        "custom_dish_profit_margin": custom_margin(m),
    }
    if include_email:
        meta["email"] = (getattr(m, "email", None) or "") if m else ""
    return meta


def bill_totals(order, manager=None):
    """Line items, subtotal and GST computed from billable batches only."""
    grouped = {}
    for batch in (order.batches or []):
        if batch.status not in BILLABLE_BATCH_STATUSES:
            continue
        for it in (batch.items or []):
            name = it.dish.name if it.dish else (it.custom_name or "Custom Dish")
            price = float(it.unit_price or 0)
            row = grouped.setdefault((name, price), {"name": name, "qty": 0, "unit_price": price})
            row["qty"] += int(it.quantity or 0)

    items = sorted(
        ({"name": r["name"], "qty": r["qty"], "amount": round(r["qty"] * r["unit_price"], 2)} for r in grouped.values()),
        key=lambda x: x["name"],
    )
    subtotal = round(sum(i["amount"] for i in items), 2)
    rate = gst_rate(manager)
    gst = round(subtotal * (rate / 100.0), 2)
    service = 0.0
    return {
        "items": items,
        "subtotal": subtotal,
        "gst_rate": rate,
        "gst": gst,
        "service_charge": service,
        "total": round(subtotal + gst + service, 2),
    }
