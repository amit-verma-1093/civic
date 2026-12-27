"""
Application configuration for CivicSignal AI.

Loads API keys and settings from .env without ever hardcoding credentials
or printing secret keys in logs.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

_PLACEHOLDER_PREFIXES = ("YOUR_", "REPLACE_", "CHANGE_ME", "<", "TODO")


def _clean_secret(value: str) -> str:
    """Return an empty string if a value is unset or still a placeholder."""
    cleaned = (value or "").strip()
    if not cleaned:
        return ""
    upper = cleaned.upper()
    if any(upper.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES):
        return ""
    return cleaned


class Config:
    """Base configuration shared across environments."""

    SECRET_KEY = _clean_secret(os.getenv("SECRET_KEY", "")) or "civicsignal-dev-secret-change-me"

    # SQLite database stored inside instance/civicsignal.db
    INSTANCE_DIR = BASE_DIR / "instance"
    DEFAULT_DB_PATH = INSTANCE_DIR / "civicsignal.db"
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Secure file upload settings
    UPLOAD_FOLDER = str(BASE_DIR / "uploads")
    MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "5"))
    MAX_CONTENT_LENGTH = MAX_UPLOAD_SIZE_MB * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # Session & CSRF protection
    WTF_CSRF_ENABLED = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Google Gemini API (server-side ONLY - never exposed to browser JS/HTML)
    GEMINI_API_KEY = _clean_secret(os.getenv("GEMINI_API_KEY", ""))
    GEMINI_MODEL = _clean_secret(os.getenv("GEMINI_MODEL", "")) or "gemini-2.5-flash"

    # Google Maps JavaScript API (frontend config - restrict by HTTP referrer in GCP!)
    GOOGLE_MAPS_API_KEY = _clean_secret(os.getenv("GOOGLE_MAPS_API_KEY", ""))

    # Duplicate detection thresholds
    DUPLICATE_SIMILARITY_THRESHOLD = float(
        os.getenv("DUPLICATE_SIMILARITY_THRESHOLD", "0.35")
    )
    DUPLICATE_DISTANCE_METERS = float(
        os.getenv("DUPLICATE_DISTANCE_METERS", "500")
    )

    # Default map center
    DEFAULT_MAP_LAT = float(os.getenv("DEFAULT_MAP_LAT", "28.6139"))
    DEFAULT_MAP_LNG = float(os.getenv("DEFAULT_MAP_LNG", "77.2090"))
    DEFAULT_MAP_ZOOM = int(os.getenv("DEFAULT_MAP_ZOOM", "12"))


class TestConfig(Config):
    """Isolated in-memory configuration for automated tests."""

    TESTING = True
    WTF_CSRF_ENABLED = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    GEMINI_API_KEY = ""
    GOOGLE_MAPS_API_KEY = ""
