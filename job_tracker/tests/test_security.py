import pytest
from app.extensions import db
from app.models import User, _utcnow
from conftest import SENT_CODES, TestConfig, build_app, make_headers

GOOD = {"email": "u@example.com", "password": "Passw0rd!x1"}


def verified_user(client, email="u@example.com"):
    client.post("/api/auth/register", json={"email": email, "password": GOOD["password"]})
    client.post("/api/auth/verify", json={"email": email, "code": SENT_CODES[email], "password": "Passw0rd!x1"})
    client.delete_cookie("access_token_cookie")
    client.delete_cookie("csrf_access_token")


def bad_login(client, email="u@example.com"):
    return client.post("/api/auth/login", json={"email": email, "password": "Wrong-pass1!"})


def test_account_locks_after_repeated_wrong_passwords(client):
    verified_user(client)
    for _ in range(4):
        assert bad_login(client).status_code == 401
    assert bad_login(client).status_code == 401  # the 5th wrong try triggers the lock
    locked = client.post("/api/auth/login", json=GOOD)  # even the right password is refused now
    assert locked.status_code == 429
    body = locked.get_json()
    assert body["code"] == "locked" and body["retry_after"] > 0 and "Retry-After" in locked.headers


def test_lock_expires_and_success_resets_the_counter(client):
    verified_user(client)
    for _ in range(5):
        bad_login(client)
    user = User.query.filter_by(email="u@example.com").first()
    user.locked_until = _utcnow().replace(microsecond=0)  # already in the past
    db.session.commit()
    assert client.post("/api/auth/login", json=GOOD).status_code == 200
    db.session.refresh(user)
    assert user.failed_logins == 0 and user.locked_until is None


def test_wrong_attempts_below_the_limit_do_not_lock(client):
    verified_user(client)
    for _ in range(3):
        bad_login(client)
    assert client.post("/api/auth/login", json=GOOD).status_code == 200


def test_login_endpoint_is_rate_limited_per_ip():
    class Limited(TestConfig):
        RATELIMIT_ENABLED = True
        LOGIN_RATE_LIMIT = "3 per minute"
        LOCKOUT_ATTEMPTS = 1000  # isolate the rate limiter from the lockout

    app = build_app(Limited)
    client = app.test_client()
    statuses = [client.post("/api/auth/login", json={"email": f"n{i}@example.com", "password": "x"}).status_code
                for i in range(5)]
    assert statuses[:3] == [404, 404, 404]
    assert statuses[3:] == [429, 429]
    assert client.post("/api/auth/login", json={"email": "n@example.com", "password": "x"}).get_json()["code"] == "rate_limited"


def test_session_cookie_is_httponly_and_needs_csrf_for_writes(client):
    client.post("/api/auth/register", json=GOOD)
    reply = client.post("/api/auth/verify", json={"email": GOOD["email"], "code": SENT_CODES[GOOD["email"]], "password": GOOD["password"]})
    cookies = reply.headers.getlist("Set-Cookie")
    access = next(c for c in cookies if c.startswith("access_token_cookie="))
    csrf = next(c for c in cookies if c.startswith("csrf_access_token="))
    assert "HttpOnly" in access and "SameSite=Lax" in access
    assert "HttpOnly" not in csrf  # the page must be able to read this one

    assert client.get("/api/applications").status_code == 200  # reads work with the cookie alone
    body = {"company": "Acme", "role": "Intern"}
    assert client.post("/api/applications", json=body).status_code == 401  # no CSRF header: refused
    token = client.get_cookie("csrf_access_token").value
    assert client.post("/api/applications", json=body, headers={"X-CSRF-TOKEN": token}).status_code == 201


def test_me_and_logout(client):
    client.post("/api/auth/register", json=GOOD)
    client.post("/api/auth/verify", json={"email": GOOD["email"], "code": SENT_CODES[GOOD["email"]], "password": GOOD["password"]})
    assert client.get("/api/auth/me").get_json()["email"] == GOOD["email"]
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_security_headers_and_json_not_cached(client):
    page = client.get("/")
    assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
    assert page.headers["X-Content-Type-Options"] == "nosniff"
    assert client.get("/api/jobs").headers["Cache-Control"] == "no-store"


def test_index_has_no_inline_script_or_token_storage(client):
    html = client.get("/").get_data(as_text=True)
    assert "<script>" not in html and "localStorage" not in html
    js = "".join(client.get(f"/static/js/{name}.js").get_data(as_text=True)
                 for name in ("api", "auth", "jobs", "tracker", "main", "state", "util", "views"))
    assert "jt_token" not in js and "innerHTML" not in js


def test_production_refuses_default_secrets():
    class Prod(TestConfig):
        APP_ENV = "production"
        SECRET_KEY = "dev-only-secret-key-change-before-deploying"

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        build_app(Prod)


def test_ready_checks_the_database(client):
    assert client.get("/ready").get_json()["status"] == "ready"


def test_resume_is_stored_in_the_database_and_owner_only(client, headers):
    import io
    job_id = client.get("/api/jobs").get_json()["items"][0]["id"]
    form = {"full_name": "Asha Rao", "phone": "9876543210", "resume": (io.BytesIO(b"%PDF-1.4 mine"), "cv.pdf")}
    client.post(f"/api/jobs/{job_id}/apply", data=form, headers=headers, content_type="multipart/form-data")
    item = client.get("/api/applications", headers=headers).get_json()["items"][0]
    assert item["resume_id"]
    url = f"/api/jobs/submissions/{item['resume_id']}/resume"
    mine = client.get(url, headers=headers)
    assert mine.status_code == 200 and mine.data == b"%PDF-1.4 mine" and mine.mimetype == "application/pdf"
    other = make_headers(client, "other@example.com")
    assert client.get(url, headers=other).status_code == 404
    assert client.get(url).status_code == 401
