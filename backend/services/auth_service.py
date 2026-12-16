import hashlib
import hmac

from flask import current_app, jsonify, request

# Manager session registry: token -> manager_id (in-memory; cleared on restart).
active_sessions = {}


def current_manager_id():
    token = request.headers.get("Authorization")
    if not token:
        return None
    return active_sessions.get(token)


def staff_token(role: str) -> str:
    # Derived from SECRET_KEY so it is stable across restarts and rotates with the key.
    key = (current_app.config.get("SECRET_KEY") or "").encode()
    return hmac.new(key, f"dineflow-staff:{role}".encode(), hashlib.sha256).hexdigest()[:32]


def require_staff(role: str):
    """Return an error response unless the caller holds the role's staff token or a manager session."""
    if current_app.config.get("DEMO_MODE"):
        return None
    provided = request.headers.get("X-Staff-Token") or ""
    if provided and hmac.compare_digest(provided, staff_token(role)):
        return None
    if current_manager_id() is not None:
        return None
    return jsonify({
        "error": "Staff access required. Open this page from the QR code in the manager's Staff Control.",
        "code": "STAFF_AUTH",
    }), 401
