import os, secrets, logging
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(r"D:\desktop\New folder\trafosense\backend")

load_dotenv(ROOT / ".env", override=True)
log = logging.getLogger("trafosense")


def _b(name, default="false"):
    return os.getenv(name, default).lower() in ("1", "true", "yes")


class Settings:
    DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{ROOT / 'trafosense.db'}")
    SECRET_KEY = os.getenv("SECRET_KEY")
    SECRET_FROM_ENV = bool(SECRET_KEY)
    if not SECRET_KEY:
        raise ValueError("SECRET_KEY not configured in .env")
    JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "60"))
    REMEMBER_ME_DAYS = int(os.getenv("REMEMBER_ME_DAYS", "7"))
    CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
    DEMO_MODE = _b("DEMO_MODE", "true")
    SEED_ADMIN_EMAIL = os.getenv("SEED_ADMIN_EMAIL", "admin@trafosense.local")
    SEED_ADMIN_PASSWORD = os.getenv("SEED_ADMIN_PASSWORD", "")
    PRIVATE_DATA_DIR = Path(os.getenv("PRIVATE_DATA_DIR", ROOT / "private_data"))
    MODEL_ARTIFACT_DIR = Path(os.getenv("MODEL_ARTIFACT_DIR", ROOT / "model_artifacts"))
    MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "50"))
    # Sensor communication status windows (seconds since last valid reading)
    ONLINE_SECONDS = int(os.getenv("ONLINE_SECONDS", "120"))
    STALE_SECONDS = int(os.getenv("STALE_SECONDS", "900"))
    COMM_CHECK_INTERVAL = int(os.getenv("COMM_CHECK_INTERVAL", "60"))
    ENABLE_BACKGROUND = _b("ENABLE_BACKGROUND", "true")
    # PLACEHOLDER alert thresholds. Replace with values from transformer/sensor specifications.
    DEFAULT_THRESHOLDS = {
        "temp_warn": 75.0, "temp_critical": 90.0,
        "loading_warn": 100.0, "loading_critical": 120.0,
        "voltage_nominal_ll": 415.0, "voltage_dev_warn": 10.0, "voltage_dev_critical": 15.0,
        "imbalance_warn": 15.0, "imbalance_critical": 25.0,
    }


settings = Settings()
