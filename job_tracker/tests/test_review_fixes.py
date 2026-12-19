"""Regression tests for the issues found in the pre-deployment review."""
import io
import threading

import pytest
import requests as http
from sqlalchemy import event, inspect

from app.extensions import db
from app.models import Application, Job, Submission, User
from app.routes.jobs import _rank
from app.services import mailer
from conftest import SENT_CODES, TestConfig, build_app, make_headers

PW = "Passw0rd!x1"


def pdf():
    return (io.BytesIO(b"%PDF-1.4 " + b"x" * 500), "cv.pdf")


def apply_form():
    return {"full_name": "Asha Rao", "phone": "9876543210", "resume": pdf()}


def post_apply(client, headers, job_id=1):
    return client.post(f"/api/jobs/{job_id}/apply", data=apply_form(), headers=headers, content_type="multipart/form-data")


# 3. pre-account hijack -------------------------------------------------------------------------------------------
def test_second_signup_cannot_choose_the_victims_password(client):
    client.post("/api/auth/register", json={"email": "v@example.com", "password": "VictimPass1!"})
    attacker = client.post("/api/auth/register", json={"email": "v@example.com", "password": "AttackerPass1!"})
    assert attacker.status_code == 429  # a code was just sent: per-address cooldown
    user = User.query.filter_by(email="v@example.com").first()
    user.email_verified = False
    from app.models import EmailCode, _utcnow
    from datetime import timedelta
    EmailCode.query.filter_by(email="v@example.com").first().created_at = _utcnow() - timedelta(minutes=5)
    db.session.commit()
    client.post("/api/auth/register", json={"email": "v@example.com", "password": "AttackerPass1!"})
    client.post("/api/auth/verify", json={"email": "v@example.com", "code": SENT_CODES["v@example.com"], "password": "VictimPass1!"})
    client.delete_cookie("access_token_cookie")
    assert client.post("/api/auth/login", json={"email": "v@example.com", "password": "AttackerPass1!"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "v@example.com", "password": "VictimPass1!"}).status_code == 200


def test_verify_requires_a_valid_password(client):
    client.post("/api/auth/register", json={"email": "n@example.com", "password": PW})
    reply = client.post("/api/auth/verify", json={"email": "n@example.com", "code": SENT_CODES["n@example.com"]})
    assert reply.status_code == 400
    assert not User.query.filter_by(email="n@example.com").first().email_verified


def test_unusable_password_before_verification(client):
    client.post("/api/auth/register", json={"email": "n@example.com", "password": PW})
    assert not User.query.filter_by(email="n@example.com").first().check_password(PW)


# 4. sample jobs off in production ---------------------------------------------------------------------------------
def test_seed_command_respects_the_flag():
    class Off(TestConfig):
        SEED_SAMPLE_JOBS = False
    app = build_app(Off)
    with app.app_context():
        db.session.query(Job).delete(); db.session.commit()
        assert app.test_cli_runner().invoke(args=["seed"]).output.startswith("Sample jobs are off")
        assert Job.query.count() == 0


def test_sample_flag_defaults_off_in_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    import importlib, app.config as cfg
    assert importlib.reload(cfg).Config.SEED_SAMPLE_JOBS is False
    monkeypatch.setenv("APP_ENV", "development")
    assert importlib.reload(cfg).Config.SEED_SAMPLE_JOBS is True


# 1. production needs real email, Postgres ------------------------------------------------------------------------
def test_production_requires_email_and_postgres():
    class Prod(TestConfig):
        APP_ENV = "production"
        JWT_COOKIE_SECURE = True
    with pytest.raises(RuntimeError) as err:
        build_app(Prod)
    assert "RESEND_API_KEY" in str(err.value) and "PostgreSQL" in str(err.value)


def test_production_boots_with_resend_and_postgres_url():
    from app.config import check_production
    check_production({"APP_ENV": "production", "SECRET_KEY": "s" * 40, "JWT_SECRET_KEY": "j" * 40, "JWT_COOKIE_SECURE": True,
                      "RESEND_API_KEY": "re_x", "EMAIL_FROM": "JobTracker <a@b.co>",
                      "SQLALCHEMY_DATABASE_URI": "postgresql://u:p@h/db"})


def test_resend_api_is_used_and_carries_the_attachment(monkeypatch):
    seen = {}

    class Reply:
        status_code = 200

    def fake_post(url, json=None, headers=None, timeout=None):
        seen.update(url=url, json=json, headers=headers, timeout=timeout)
        return Reply()

    monkeypatch.setattr(mailer.requests, "post", fake_post)
    cfg = {"RESEND_API_KEY": "re_secret", "EMAIL_FROM": "JT <no-reply@x.co>", "APPLICATIONS_INBOX": "hr@x.co"}
    assert mailer._deliver(cfg, "u@example.com", "Your code", "123456") is True  # (send_code is stubbed in conftest)
    assert seen["url"] == "https://api.resend.com/emails" and seen["json"]["to"] == ["u@example.com"]
    assert seen["headers"]["Authorization"] == "Bearer re_secret" and seen["timeout"] <= 10

    class J: title, company, location = "Dev", "Acme", "Pune"
    status = mailer.send_application(cfg, J, "me@example.com", {"full_name": "A B", "phone": "9876543210", "cover_letter": ""},
                                     b"%PDF-1.4 x", "cv.pdf")
    assert status == "sent" and seen["json"]["attachments"][0]["filename"] == "cv.pdf"
    assert seen["json"]["reply_to"] == "me@example.com"


def test_email_failures_are_reported_not_raised(monkeypatch):
    def boom(*a, **k): raise http.ConnectionError("down")
    monkeypatch.setattr(mailer.requests, "post", boom)
    assert mailer._deliver({"RESEND_API_KEY": "k", "EMAIL_FROM": "a@b.co"}, "u@example.com", "s", "t") is False


# 7. resume bytes are not loaded for lists ------------------------------------------------------------------------
def test_application_lists_do_not_load_resume_bytes(client, headers):
    assert post_apply(client, headers).status_code == 201
    db.session.expire_all()
    seen = []
    @event.listens_for(db.engine, "before_cursor_execute")
    def grab(conn, cur, stmt, params, ctx, many): seen.append(stmt)
    client.get("/api/applications", headers=headers); client.get("/api/applications/stats", headers=headers)
    event.remove(db.engine, "before_cursor_execute", grab)
    assert any("submissions" in s for s in seen) and not any("resume_data" in s for s in seen)
    sub = Submission.query.first()
    assert client.get(f"/api/jobs/submissions/{sub.id}/resume", headers=headers).data.startswith(b"%PDF")


# 8. double apply -------------------------------------------------------------------------------------------------
def test_unique_index_stops_duplicate_submissions(client, headers):
    assert post_apply(client, headers).status_code == 201
    assert any(i["unique"] for i in inspect(db.engine).get_indexes("submissions") if i["name"] == "uq_submissions_user_job")
    assert post_apply(client, headers).status_code == 409
    # simulate the race: the pre-check passes, the insert collides
    user = User.query.first()
    db.session.add(Application(user_id=user.id, company="x", role="y"))
    db.session.flush()
    db.session.add(Submission(user_id=user.id, job_id=1, application_id=1, full_name="A B", phone="9876543210",
                              resume_name="a.pdf", resume_data=b"%PDF"))
    with pytest.raises(Exception):
        db.session.commit()
    db.session.rollback()


def test_email_is_sent_only_after_the_application_is_saved(client, headers, monkeypatch):
    calls = []
    def fake(cfg, job, email, details, content, name):
        calls.append(Submission.query.filter_by(job_id=job.id).count())  # already committed when we mail
        return "sent"
    monkeypatch.setattr("app.services.mailer.send_application", fake)
    assert post_apply(client, headers).get_json()["email_status"] == "sent"
    assert calls == [1]
    assert Submission.query.first().email_status == "sent"


# 9. deletion removes stored personal data ------------------------------------------------------------------------
def test_deleting_an_application_deletes_its_resume_and_allows_reapply(client, headers):
    app_id = post_apply(client, headers).get_json()["application"]["id"]
    assert client.delete(f"/api/applications/{app_id}", headers=headers).status_code == 200
    assert Submission.query.count() == 0
    assert post_apply(client, headers).status_code == 201


def test_account_deletion_erases_everything(client, headers):
    post_apply(client, headers)
    other = make_headers(client, "other@example.com")
    assert client.delete("/api/auth/account", json={"password": "nope"}, headers=headers).status_code == 403
    assert client.delete("/api/auth/account", json={"password": PW}, headers=headers).status_code == 200
    assert User.query.filter_by(email="user@example.com").count() == 0
    assert Application.query.count() == 0 and Submission.query.count() == 0
    assert client.get("/api/applications", headers=other).status_code == 200  # other users untouched


# 10. whole-word skill matching -----------------------------------------------------------------------------------
def job(title, tags, desc=""):
    return {"title": title, "company": "Co", "tags": tags, "description": desc, "days_ago": 1}


def test_matching_uses_whole_words():
    jobs = [job("Web Dev", ["JavaScript", "CSS"]), job("Backend", ["Django"]), job("Trainee Engineer", []),
            job("Java Dev", ["Java", "Node.js", "C++"])]
    assert [j["title"] for j in _rank(jobs, ["java"])] == ["Java Dev"]
    assert _rank(jobs, ["go"]) == []
    assert _rank(jobs, ["ai"]) == []
    assert [j["title"] for j in _rank(jobs, ["node.js"])] == ["Java Dev"]
    assert [j["title"] for j in _rank(jobs, ["c++"])] == ["Java Dev"]


def test_match_uses_live_boards_when_configured(monkeypatch):
    class Boards(TestConfig):
        GREENHOUSE_BOARDS = ["acme"]
    monkeypatch.setattr("app.services.greenhouse.all_jobs", lambda tokens, ttl: [
        {"id": "gh-acme-1", "title": "Python Engineer", "company": "Acme", "location": "Remote", "job_type": "Full-time",
         "salary": "", "tags": ["Eng"], "description": "Python and SQL", "days_ago": 2, "apply_url": "https://acme.test/1"}])
    app = build_app(Boards)
    with app.app_context():
        data = app.test_client().post("/api/jobs/match", json={"skills": "python"}).get_json()
        assert data["source"] == "boards" and data["items"][0]["direct_apply"] is False
        assert data["items"][0]["apply_url"] == "https://acme.test/1"


# 11. time zone ---------------------------------------------------------------------------------------------------
def test_today_uses_the_app_timezone(monkeypatch):
    from app import timeutil
    monkeypatch.setenv("APP_TIMEZONE", "Pacific/Kiritimati")  # UTC+14
    ahead = timeutil.today()
    monkeypatch.setenv("APP_TIMEZONE", "Pacific/Pago_Pago")  # UTC-11
    behind = timeutil.today()
    assert (ahead - behind).days in (0, 1)
    monkeypatch.setenv("APP_TIMEZONE", "Not/AZone")
    assert timeutil.today()  # falls back to UTC instead of crashing


# misc ------------------------------------------------------------------------------------------------------------
def test_sample_jobs_are_flagged_for_direct_apply(client):
    assert all(j["direct_apply"] is True for j in client.get("/api/jobs").get_json()["items"])


def test_csp_no_longer_allows_a_cdn_and_chart_is_self_hosted(client):
    assert "jsdelivr" not in client.get("/").headers["Content-Security-Policy"]
    assert client.get("/static/vendor/chart.umd.js").status_code == 200
    assert b"cdn.jsdelivr" not in client.get("/").data


def test_unexpected_errors_return_json(client, monkeypatch):
    client.application.config["PROPAGATE_EXCEPTIONS"] = False
    client.application.config["TESTING"] = False
    monkeypatch.setattr("app.routes.jobs.Job.query", None)
    reply = client.get("/api/jobs")
    assert reply.status_code == 500 and "error" in reply.get_json()


def test_postgres_urls_name_the_psycopg2_driver(monkeypatch):
    import importlib, app.config as cfg
    for given in ("postgres://u:p@h:5432/db", "postgresql://u:p@h:5432/db"):
        monkeypatch.setenv("DATABASE_URL", given)
        assert importlib.reload(cfg).Config.SQLALCHEMY_DATABASE_URI == "postgresql+psycopg2://u:p@h:5432/db"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///x.db")
    assert importlib.reload(cfg).Config.SQLALCHEMY_DATABASE_URI == "sqlite:///x.db"
    monkeypatch.delenv("DATABASE_URL")
    importlib.reload(cfg)
