from flask import current_app

from models import db, OrderBatch
from services.activity_store import log_event, summarize_dishes

def _batch_requirements(batch):
    """Total quantity needed per ingredient across every item in the batch."""
    needed = {}
    for item in (batch.items or []):
        qty = float(item.quantity or 1)
        if item.is_custom:
            rows = [(cdi.ingredient, cdi.quantity_required) for cdi in (item.custom_dish_ingredients or [])]
        else:
            rows = [(di.ingredient, di.quantity_required) for di in (item.dish.ingredients if item.dish else [])]
        for ingredient, per_unit in rows:
            if ingredient is None:
                continue
            prev = needed.get(ingredient.id, (ingredient, 0.0))[1]
            needed[ingredient.id] = (ingredient, prev + float(per_unit or 0) * qty)
    return needed


def approve_order_batch(batch_id):
    """Approve batch: check all stock first, then deduct atomically and mark accepted."""
    batch = db.session.get(OrderBatch, batch_id)
    if not batch or batch.status != 'sent':
        return False, "Invalid batch"

    try:
        needed = _batch_requirements(batch)
        for ingredient, req_qty in needed.values():
            if float(ingredient.current_quantity or 0) < req_qty:
                return False, f"Low stock: {ingredient.name}"

        for ingredient, req_qty in needed.values():
            ingredient.current_quantity = float(ingredient.current_quantity or 0) - req_qty

        batch.status = 'accepted'
        db.session.commit()
        try:
            order = batch.order
            table = order.table if order else None
            tno = table.table_number if table else None
            total = sum((float(it.unit_price or 0) * float(it.quantity or 0)) for it in (batch.items or []))
            items_qty = sum(int(it.quantity or 0) for it in (batch.items or []))
            items_count = len(list(batch.items or []))
            log_event(
                "order_accepted",
                f"Manager accepted Batch #{batch.id} for Table {tno} · ₹{round(total, 0):.0f}",
                table_number=tno,
                order_id=order.id if order else None,
                batch_id=batch.id,
                meta={
                    "items_qty": items_qty,
                    "items_count": items_count,
                    "amount": float(total or 0),
                    "dish_summary": summarize_dishes(batch.items, max_items=2),
                },
            )
        except Exception:
            pass
        return True, "Approved and inventory updated"
    except Exception:
        db.session.rollback()
        current_app.logger.exception("approve_order_batch failed")
        return False, "Could not approve order"

def reject_order_batch(batch_id):
    """Reject: delete batch"""
    batch = db.session.get(OrderBatch, batch_id)
    if batch and batch.status == 'sent':
        try:
            order = batch.order
            batch_total = sum((it.unit_price or 0) * (it.quantity or 0) for it in (batch.items or []))
            db.session.delete(batch)
            if order:
                # Keep bill accurate: subtract rejected batch amount.
                order.total_amount = float(order.total_amount or 0) - float(batch_total or 0)
                if order.total_amount < 0:
                    order.total_amount = 0
            db.session.commit()
            try:
                table = order.table if order else None
                tno = table.table_number if table else None
                items_qty = sum(int(it.quantity or 0) for it in (batch.items or []))
                items_count = len(list(batch.items or []))
                log_event(
                    "order_rejected",
                    f"Manager rejected Batch #{batch_id} for Table {tno}",
                    table_number=tno,
                    order_id=order.id if order else None,
                    batch_id=batch_id,
                    meta={
                        "items_qty": items_qty,
                        "items_count": items_count,
                        "amount": float(batch_total or 0),
                        "dish_summary": summarize_dishes(batch.items, max_items=2),
                    },
                )
            except Exception:
                pass
            return True
        except Exception:
            db.session.rollback()
            return False
    return False
