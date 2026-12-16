import os
from dotenv import load_dotenv

# Load .env from parent directory (project root)
env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')
# Always prefer values from the local .env in this project (dev environment).
# This avoids confusion when Windows session env vars are already set.
load_dotenv(dotenv_path=env_path, override=True)


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


class Config:
    # Demo conveniences: manual table picker, open chef/waiter pages, demo manager seed.
    DEMO_MODE = env_flag("DINEFLOW_DEMO_MODE")

    # Required: app.py refuses to start without it. Signs manager JWTs and derives staff tokens.
    SECRET_KEY = (os.environ.get("SECRET_KEY") or "").strip() or None

    # Timezone used for storing/displaying local timestamps (sqlite stores naive datetimes).
    # Default is Asia/Kolkata for this project.
    TIMEZONE = os.environ.get("APP_TIMEZONE") or "Asia/Kolkata"
    
    # Database
    SQLALCHEMY_DATABASE_URI = (os.environ.get("DATABASE_URL") or "").strip() or "sqlite:///restaurant.db"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # The frontend is served same-origin by Flask; CORS only matters for a separately hosted UI.
    CORS_ALLOWED_ORIGINS = [
        o.strip()
        for o in (os.environ.get("CORS_ORIGINS") or "http://localhost:5000,http://127.0.0.1:5000").split(",")
        if o.strip()
    ]

    DEBUG = env_flag("FLASK_DEBUG")
    # 127.0.0.1 = this machine only. Set HOST=0.0.0.0 to let phones on the LAN scan QR codes.
    HOST = (os.environ.get("HOST") or "127.0.0.1").strip()
    PORT = int(os.environ.get("PORT") or 5000)
