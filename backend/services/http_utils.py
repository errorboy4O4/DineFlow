import math

from flask import current_app, jsonify, request


def json_body():
    """Parsed JSON object body, or None if the body is missing, malformed or not an object."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def bad_json():
    return jsonify({"error": "Request body must be a JSON object"}), 400


def server_error(context: str, message: str = "Something went wrong. Please try again."):
    current_app.logger.exception(context)
    return jsonify({"error": message}), 500


def parse_number(value, field: str, *, minimum: float = 0.0, exclusive_min: bool = False, maximum=None):
    """Return (float, None) or (None, error message)."""
    try:
        if isinstance(value, bool):
            raise ValueError
        out = float(value)
    except (TypeError, ValueError):
        return None, f"{field} must be a number"
    if math.isnan(out) or math.isinf(out):
        return None, f"{field} must be a number"
    if out < minimum or (exclusive_min and out == minimum):
        return None, f"{field} must be {'greater than' if exclusive_min else 'at least'} {minimum:g}"
    if maximum is not None and out > maximum:
        return None, f"{field} must be at most {maximum:g}"
    return out, None
