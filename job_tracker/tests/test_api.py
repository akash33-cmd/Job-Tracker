from datetime import date, timedelta
from conftest import make_headers, SENT_CODES


def add(client, headers, **overrides):
    body = {"company": "Acme", "role": "Python Intern"}
    body.update(overrides)
    return client.post("/api/applications", json=body, headers=headers)


def test_home_and_health(client):
    assert client.get("/").status_code == 200
    assert client.get("/health").get_json()["status"] == "running"


def test_register_validation_and_duplicate(client):
    assert client.post("/api/auth/register", json={"email": 123, "password": "Passw0rd!x1"}).status_code == 400
    assert client.post("/api/auth/register", json={"email": "a@b.co", "password": "short"}).status_code == 400
    ok = {"email": "a@b.co", "password": "Passw0rd!x1"}
    assert client.post("/api/auth/register", json=ok).status_code == 201
    client.post("/api/auth/verify", json={"email": "a@b.co", "code": SENT_CODES["a@b.co"], "password": "Passw0rd!x1"})
    assert client.post("/api/auth/register", json=ok).status_code == 409


def test_login_wrong_password(client):
    client.post("/api/auth/register", json={"email": "a@b.co", "password": "Passw0rd!x1"})
    client.post("/api/auth/verify", json={"email": "a@b.co", "code": SENT_CODES["a@b.co"], "password": "Passw0rd!x1"})
    assert client.post("/api/auth/login", json={"email": "a@b.co", "password": "wrongpass1"}).status_code == 401


def test_requires_token(client):
    assert client.get("/api/applications").status_code == 401


def test_create_validation(client, headers):
    assert add(client, headers, company="").status_code == 400
    assert add(client, headers, status="Maybe").status_code == 400
    assert add(client, headers, applied_date="20-12-2026").status_code == 400
    assert add(client, headers).status_code == 201


def test_update_and_delete(client, headers):
    app_id = add(client, headers).get_json()["application"]["id"]
    changed = client.put(f"/api/applications/{app_id}", json={"status": "Interview"}, headers=headers)
    assert changed.get_json()["application"]["status"] == "Interview"
    assert client.delete(f"/api/applications/{app_id}", headers=headers).status_code == 200
    assert client.get(f"/api/applications/{app_id}", headers=headers).status_code == 404


def test_users_cannot_see_each_others_data(client, headers):
    app_id = add(client, headers).get_json()["application"]["id"]
    other = make_headers(client, "other@example.com")
    assert client.get(f"/api/applications/{app_id}", headers=other).status_code == 404
    assert client.delete(f"/api/applications/{app_id}", headers=other).status_code == 404
    assert client.get("/api/applications", headers=other).get_json()["items"] == []


def test_filter_search_and_pagination(client, headers):
    add(client, headers, company="Google", status="Interview")
    add(client, headers, company="Zoho")
    add(client, headers, company="Infosys")
    by_status = client.get("/api/applications?status=Interview", headers=headers).get_json()
    assert by_status["pagination"]["total_items"] == 1
    found = client.get("/api/applications?search=zoh", headers=headers).get_json()
    assert found["items"][0]["company"] == "Zoho"
    page = client.get("/api/applications?per_page=2&page=2", headers=headers).get_json()
    assert len(page["items"]) == 1 and page["pagination"]["total_pages"] == 2


def test_stats_and_follow_up(client, headers):
    old = (date.today() - timedelta(days=10)).isoformat()
    add(client, headers, company="Old Co", applied_date=old)
    add(client, headers, company="New Co")
    add(client, headers, company="Reply Co", status="Offer", applied_date=old)
    stats = client.get("/api/applications/stats", headers=headers).get_json()
    assert stats["total"] == 3
    assert stats["by_status"]["Offer"] == 1
    assert stats["response_rate"] == 33.3
    assert [item["company"] for item in stats["follow_up"]] == ["Old Co"]
    assert len(stats["per_week"]) == 8


def test_weak_passwords_rejected(client):
    for weak in ["Sh0rt!a", "alllowercase1!", "ALLUPPERCASE1!", "NoNumbers!!aa", "NoSpecial123aa"]:
        reply = client.post("/api/auth/register", json={"email": "a@b.co", "password": weak})
        assert reply.status_code == 400, weak


def test_invalid_emails_rejected(client):
    for bad in ["plain", "a@b", "a@b.c", "a b@c.com"]:
        reply = client.post("/api/auth/register", json={"email": bad, "password": "Passw0rd!x1"})
        assert reply.status_code == 400, bad


def test_login_without_account_says_so(client):
    reply = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "Passw0rd!x1"})
    assert reply.status_code == 404
    assert reply.get_json()["code"] == "no_account"


def test_jobs_are_public_and_searchable(client):
    everything = client.get("/api/jobs").get_json()
    assert everything["pagination"]["total_items"] >= 10
    found = client.get("/api/jobs?what=python&where=bengaluru").get_json()["items"]
    assert found and all("bengaluru" in job["location"].lower() for job in found)
    interns = client.get("/api/jobs?type=Internship").get_json()["items"]
    assert interns and all(job["job_type"] == "Internship" for job in interns)


class FakeReply:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


ADZUNA_SAMPLE = {"count": 41, "results": [{
    "id": "123", "title": "<strong>Python</strong> Developer Intern", "created": "2026-12-18T08:00:00Z",
    "company": {"display_name": "Acme Pvt Ltd"}, "location": {"display_name": "Bengaluru, Karnataka"},
    "description": "Build APIs with <strong>Python</strong> &amp; SQL...", "redirect_url": "https://www.adzuna.in/land/ad/123",
    "salary_min": 300000, "salary_max": 500000, "salary_is_predicted": "1", "contract_time": "full_time",
    "category": {"label": "IT Jobs"}}]}


def enable_adzuna(client):
    from app.services import cache
    cache.reset()
    client.application.config.update(ADZUNA_APP_ID="id123", ADZUNA_APP_KEY="secretkey456", ADZUNA_COUNTRY="in")


def test_live_jobs_from_adzuna(client, monkeypatch):
    enable_adzuna(client)
    seen = {}

    def fake_get(url, params=None, timeout=None):
        seen.update(url=url, params=params)
        return FakeReply(ADZUNA_SAMPLE)

    monkeypatch.setattr("app.services.adzuna.requests.get", fake_get)
    body = client.get("/api/jobs?what=python&type=Internship")
    data = body.get_json()
    assert data["source"] == "adzuna"
    assert "/jobs/in/search/1" in seen["url"] and seen["params"]["what"] == "python intern"
    job = data["items"][0]
    assert job["title"] == "Python Developer Intern" and job["job_type"] == "Internship"
    assert job["salary"] == "₹3 - ₹5 LPA (estimated)" and job["apply_url"].startswith("https://")
    assert data["pagination"]["total_items"] == 41 and data["pagination"]["total_pages"] == 6
    assert b"secretkey456" not in body.data


def test_adzuna_failure_falls_back_to_sample(client, monkeypatch):
    import requests
    enable_adzuna(client)

    def boom(*args, **kwargs):
        raise requests.ConnectionError("http://x?app_key=secretkey456")

    monkeypatch.setattr("app.services.adzuna.requests.get", boom)
    body = client.get("/api/jobs")
    data = body.get_json()
    assert data["source"] == "sample" and data["notice"] and data["items"]
    assert b"secretkey456" not in body.data


import io


def apply_form(**overrides):
    data = {"full_name": "Asha Rao", "phone": "98765 43210", "cover_letter": "Hello",
            "resume": (io.BytesIO(b"%PDF-1.4 fake resume"), "my cv.pdf")}
    data.update(overrides)
    return data


def first_job_id(client):
    return client.get("/api/jobs").get_json()["items"][0]["id"]


def test_apply_requires_login(client):
    reply = client.post(f"/api/jobs/{first_job_id(client)}/apply", data=apply_form(), content_type="multipart/form-data")
    assert reply.status_code == 401


def test_apply_saves_to_tracker_and_blocks_duplicates(client, headers):
    job_id = first_job_id(client)
    reply = client.post(f"/api/jobs/{job_id}/apply", data=apply_form(), headers=headers, content_type="multipart/form-data")
    assert reply.status_code == 201
    assert reply.get_json()["email_status"] == "not_configured"
    tracked = client.get("/api/applications", headers=headers).get_json()["items"]
    assert tracked[0]["status"] == "Applied"
    again = client.post(f"/api/jobs/{job_id}/apply", data=apply_form(), headers=headers, content_type="multipart/form-data")
    assert again.status_code == 409


def test_apply_validation(client, headers):
    job_id = first_job_id(client)
    cases = [
        apply_form(phone="12ab"),
        apply_form(full_name=""),
        apply_form(resume=(io.BytesIO(b"not a pdf"), "cv.pdf")),
        apply_form(resume=(io.BytesIO(b"%PDF" + b"0" * (2 * 1024 * 1024 + 10)), "big.pdf")),
    ]
    for case in cases:
        reply = client.post(f"/api/jobs/{job_id}/apply", data=case, headers=headers, content_type="multipart/form-data")
        assert reply.status_code == 400
    assert client.get("/api/applications", headers=headers).get_json()["items"] == []


def test_apply_emails_the_company(client, headers, monkeypatch):
    client.application.config.update(SMTP_HOST="smtp.test", SMTP_USER="u", SMTP_PASSWORD="p",
                                     APPLICATIONS_INBOX="hr@demo.test")
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None): sent["host"] = host
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def starttls(self): pass
        def login(self, user, password): pass
        def send_message(self, msg): sent["msg"] = msg

    monkeypatch.setattr("app.services.mailer.smtplib.SMTP", FakeSMTP)
    reply = client.post(f"/api/jobs/{first_job_id(client)}/apply", data=apply_form(), headers=headers, content_type="multipart/form-data")
    assert reply.get_json()["email_status"] == "sent"
    assert sent["msg"]["To"] == "hr@demo.test" and sent["msg"]["Reply-To"] == "user@example.com"
    assert len(list(sent["msg"].iter_attachments())) == 1


def register_user(client, email="new@example.com"):
    return client.post("/api/auth/register", json={"email": email, "password": "Passw0rd!x1"})


def test_account_needs_email_verification(client):
    assert register_user(client).get_json()["verification_required"] is True
    login = client.post("/api/auth/login", json={"email": "new@example.com", "password": "Passw0rd!x1"})
    assert login.status_code == 403 and login.get_json()["code"] == "unverified"
    wrong = client.post("/api/auth/verify", json={"email": "new@example.com", "code": "000000", "password": "Passw0rd!x1"})
    assert wrong.status_code == 400
    ok = client.post("/api/auth/verify", json={"email": "new@example.com", "code": SENT_CODES["new@example.com"], "password": "Passw0rd!x1"})
    assert ok.status_code == 200 and "access_token" in ok.get_json()
    assert client.post("/api/auth/login", json={"email": "new@example.com", "password": "Passw0rd!x1"}).status_code == 200


def test_too_many_wrong_codes_locks_the_code(client):
    register_user(client)
    for _ in range(5):
        client.post("/api/auth/verify", json={"email": "new@example.com", "code": "000000", "password": "Passw0rd!x1"})
    right = client.post("/api/auth/verify", json={"email": "new@example.com", "code": SENT_CODES["new@example.com"], "password": "Passw0rd!x1"})
    assert right.status_code == 429


def test_resend_has_a_cooldown(client):
    register_user(client)
    again = client.post("/api/auth/resend", json={"email": "new@example.com"})
    assert again.status_code == 429 and again.get_json()["code"] == "cooldown"


def test_fake_and_temporary_emails_are_blocked(client, monkeypatch):
    temp = client.post("/api/auth/register", json={"email": "x@mailinator.com", "password": "Passw0rd!x1"})
    assert temp.status_code == 400
    client.application.config["CHECK_EMAIL_DOMAIN"] = True
    monkeypatch.setattr("app.services.email_check.domain_can_receive_mail", lambda domain: False)
    fake = client.post("/api/auth/register", json={"email": "me@notarealdomain-xyz.com", "password": "Passw0rd!x1"})
    assert fake.status_code == 400 and "mail server" in fake.get_json()["error"]
