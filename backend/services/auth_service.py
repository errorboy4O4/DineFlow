import hashlib
import hmac
from datetime import datetime, timedelta, timezone

import jwt
from flask import current_app, jsonify, request

MANAGER_TOKEN_TTL = timedelta(hours=12)

# Live manager sessions: token -> manager_id. In-memory, so a restart or logout ends a session
# even before the JWT's own expiry.
active_sessions = {}


def _bearer_token():
    token = (request.headers.get("Authorization") or "").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    return token


def issue_manager_token(manager_id: int) -> str:
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"manager_id": manager_id, "iat": now, "exp": now + MANAGER_TOKEN_TTL},
        current_app.config["SECRET_KEY"],
        algorithm="HS256",
    )
    active_sessions[token] = manager_id
    return token


def revoke_current_token() -> bool:
    return active_sessions.pop(_bearer_token(), None) is not None


def current_manager_id():
    """Manager id for a valid, unexpired, unrevoked JWT; otherwise None."""
    token = _bearer_token()
    if not token or token not in active_sessions:
        return None
    try:
        claims = jwt.decode(
            token,
            current_app.config["SECRET_KEY"],
            algorithms=["HS256"],
            options={"require": ["exp", "manager_id"]},
        )
    except jwt.InvalidTokenError:
        active_sessions.pop(token, None)
        return None
    if claims["manager_id"] != active_sessions.get(token):
        return None
    return claims["manager_id"]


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
