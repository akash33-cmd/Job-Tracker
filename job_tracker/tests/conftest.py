import pytest
from app import create_app
from app.config import Config
from app.extensions import db
from app.seed import seed_jobs
from app.services import cache


SENT_CODES = {}


@pytest.fixture(autouse=True)
def capture_codes(monkeypatch):
    SENT_CODES.clear()
    cache.reset()

    def fake_send(cfg, to_email, code):
        SENT_CODES[to_email] = code
        return "email"

    monkeypatch.setattr("app.services.mailer.send_code", fake_send)


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key-for-unit-tests-0123456789"
    JWT_SECRET_KEY = "test-jwt-secret-key-for-unit-tests-0123456789"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    JWT_ACCESS_TOKEN_EXPIRES = False
    CHECK_EMAIL_DOMAIN = False
    RATELIMIT_ENABLED = False
    RATELIMIT_STORAGE_URI = "memory://"
    REDIS_URL = ""
    GREENHOUSE_BOARDS = []
    ADZUNA_APP_ID = ""
    ADZUNA_APP_KEY = ""
    APP_ENV = "testing"


def build_app(config_class=TestConfig):
    app = create_app(config_class)
    with app.app_context():
        db.create_all()
        seed_jobs()
    return app


@pytest.fixture()
def client():
    app = build_app()
    with app.app_context():
        yield app.test_client()
        db.session.remove()
        db.drop_all()


def make_headers(client, email="user@example.com"):
    """Register + verify, then return Bearer headers. The cookie is dropped so tests exercise the header path."""
    client.post("/api/auth/register", json={"email": email, "password": "Passw0rd!x1"})
    token = client.post("/api/auth/verify", json={"email": email, "code": SENT_CODES[email], "password": "Passw0rd!x1"}).get_json()["access_token"]
    client.delete_cookie("access_token_cookie")
    client.delete_cookie("csrf_access_token")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def headers(client):
    return make_headers(client)
