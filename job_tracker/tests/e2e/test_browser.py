"""One real-browser journey: sign up, verify by code, find a job, track it, see it in the tracker.

Runs the actual Flask app on a local port with a temporary database. Needs:
    pip install -r requirements-dev.txt && playwright install chromium
Skipped automatically when Playwright or its browser is not installed.
"""
import os
import tempfile
import threading

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
from werkzeug.serving import make_server

from app.extensions import db
from conftest import SENT_CODES, TestConfig, build_app

pytestmark = pytest.mark.e2e


@pytest.fixture()
def live_server():
    path = os.path.join(tempfile.mkdtemp(), "e2e.db")

    class E2E(TestConfig):
        SQLALCHEMY_DATABASE_URI = "sqlite:///" + path

    app = build_app(E2E)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    with app.app_context():
        db.session.remove()


@pytest.fixture()
def page(live_server):
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as error:  # browser binary missing
            pytest.skip(f"Chromium is not installed: {error}")
        context = browser.new_context()
        # Chart.js is self-hosted; blocking any CDN must change nothing.
        context.route("**/cdn.jsdelivr.net/**", lambda route: route.abort())
        yield context.new_page()
        browser.close()


def test_sign_up_track_a_job_and_sign_out(page, live_server):
    problems = []
    page.on("pageerror", lambda error: problems.append(str(error)))

    page.goto(live_server)
    page.wait_for_selector(".job")
    job_title = page.inner_text("#d-title")
    job_company = page.inner_text("#d-company").split(" - ")[0]

    page.click("#d-track")  # not signed in: asks you to sign in first
    page.wait_for_selector("#view-auth:not(.hidden)")
    page.click("#tab-register")
    page.fill("#a-email", "e2e@example.com")
    page.fill("#a-pass", "Passw0rd!x1")
    page.fill("#a-pass2", "Passw0rd!x1")
    page.click("#auth-submit")

    page.wait_for_selector("#verify-panel:not(.hidden)")
    page.fill("#v-code", SENT_CODES["e2e@example.com"])
    page.click("#v-submit")

    page.wait_for_selector("#view-tracker:not(.hidden)")
    page.wait_for_selector("#rows tr")
    assert job_company in page.inner_text("#rows")
    assert job_title in page.inner_text("#rows")

    # The session is a cookie JavaScript cannot read, and nothing secret sits in localStorage.
    assert "access_token_cookie" not in page.evaluate("document.cookie")
    assert page.evaluate("Object.keys(localStorage)") == ["jt_email"]

    page.reload()  # still signed in after a reload
    page.wait_for_selector("#who:not(.hidden)")
    page.click("#logout")
    page.wait_for_selector("#signin:not(.hidden)")
    assert problems == []
