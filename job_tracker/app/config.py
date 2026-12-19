import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

DEV_SECRET = "dev-only-secret-key-change-before-deploying"
DEV_JWT_SECRET = "dev-only-jwt-secret-key-change-before-deploying"


def _flag(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _database_url():
    url = os.getenv("DATABASE_URL", "sqlite:///job_tracker.db")
    # Hosts hand out "postgres://" or "postgresql://". Newer SQLAlchemy (2.1+) would pick the psycopg v3 driver for
    # the latter, but this project ships psycopg2, so name the driver explicitly.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


class Config:
    APP_ENV = os.getenv("APP_ENV", "development")
    SECRET_KEY = os.getenv("SECRET_KEY", DEV_SECRET)
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Browsers sign in with an httpOnly cookie (JavaScript cannot read it, so an XSS bug cannot steal it).
    # API clients may still send "Authorization: Bearer <token>"; that path needs no CSRF token.
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", DEV_JWT_SECRET)
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=4)
    JWT_TOKEN_LOCATION = ["headers", "cookies"]
    JWT_COOKIE_SECURE = _flag("COOKIE_SECURE", False)  # set true behind HTTPS
    JWT_COOKIE_SAMESITE = "Lax"
    JWT_COOKIE_CSRF_PROTECT = True

    CHECK_EMAIL_DOMAIN = _flag("CHECK_EMAIL_DOMAIN", True)
    MAX_CONTENT_LENGTH = 3 * 1024 * 1024
    PROXY_HOPS = int(os.getenv("PROXY_HOPS", "0"))  # how many reverse proxies sit in front of the app

    # Brute-force protection.
    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI") or os.getenv("REDIS_URL") or "memory://"
    LOGIN_RATE_LIMIT = os.getenv("LOGIN_RATE_LIMIT", "10 per minute;100 per day")
    REGISTER_RATE_LIMIT = os.getenv("REGISTER_RATE_LIMIT", "10 per hour")
    CODE_RATE_LIMIT = os.getenv("CODE_RATE_LIMIT", "30 per hour")
    LOCKOUT_ATTEMPTS = int(os.getenv("LOCKOUT_ATTEMPTS", "5"))
    LOCKOUT_MINUTES = int(os.getenv("LOCKOUT_MINUTES", "15"))

    # Shared cache for job searches (Redis when REDIS_URL is set, otherwise per-process memory).
    REDIS_URL = os.getenv("REDIS_URL", "")
    CACHE_SECONDS = int(os.getenv("CACHE_SECONDS", "600"))

    # Sample (fictional) jobs are for demos: on by default in development, off in production.
    SEED_SAMPLE_JOBS = _flag("SEED_SAMPLE_JOBS", os.getenv("APP_ENV", "development") != "production")
    APPLY_RATE_LIMIT = os.getenv("APPLY_RATE_LIMIT", "20 per hour")

    # Email. Option 1 (works on every host, including Render's free plan): an HTTPS email API (Resend).
    # Option 2: classic SMTP (blocked on some free hosts). Resend wins when both are set.
    RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
    EMAIL_FROM = os.getenv("EMAIL_FROM", "")
    # Direct applications are emailed to APPLICATIONS_INBOX (for the sample companies, use your own email).
    APPLICATIONS_INBOX = os.getenv("APPLICATIONS_INBOX", "")
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = os.getenv("SMTP_PORT", "587")
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM = os.getenv("SMTP_FROM", "")

    # Live jobs, option 1: Adzuna aggregator (free keys from https://developer.adzuna.com).
    ADZUNA_APP_ID = os.getenv("ADZUNA_APP_ID", "")
    ADZUNA_APP_KEY = os.getenv("ADZUNA_APP_KEY", "")
    ADZUNA_COUNTRY = os.getenv("ADZUNA_COUNTRY", "in")
    # Live jobs, option 2: public Greenhouse job boards, no key needed. Comma-separated board tokens.
    GREENHOUSE_BOARDS = [t.strip() for t in os.getenv("GREENHOUSE_BOARDS", "").split(",") if t.strip()]


def check_production(config):
    """Refuse to boot in production with the built-in development secrets."""
    if config.get("APP_ENV") != "production":
        return
    problems = []
    if config.get("SECRET_KEY") in (DEV_SECRET, "") or len(config.get("SECRET_KEY") or "") < 32:
        problems.append("SECRET_KEY must be set to a random value of 32+ characters")
    if config.get("JWT_SECRET_KEY") in (DEV_JWT_SECRET, "") or len(config.get("JWT_SECRET_KEY") or "") < 32:
        problems.append("JWT_SECRET_KEY must be set to a random value of 32+ characters")
    if not config.get("JWT_COOKIE_SECURE"):
        problems.append("COOKIE_SECURE must be true so the session cookie only travels over HTTPS")
    if not (config.get("RESEND_API_KEY") or config.get("SMTP_HOST")):
        problems.append("set RESEND_API_KEY (+ EMAIL_FROM) or SMTP_HOST, otherwise sign-up codes cannot be emailed")
    if config.get("RESEND_API_KEY") and not config.get("EMAIL_FROM"):
        problems.append("EMAIL_FROM is required with RESEND_API_KEY")
    if str(config.get("SQLALCHEMY_DATABASE_URI", "")).startswith("sqlite"):
        problems.append("DATABASE_URL must point to PostgreSQL (SQLite files are lost on most hosts)")
    if problems:
        raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))
