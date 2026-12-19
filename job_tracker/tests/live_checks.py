"""Contract checks against the real services. Run on purpose, never in CI:

    ADZUNA_APP_ID=... ADZUNA_APP_KEY=... GREENHOUSE_TEST_BOARD=<token> pytest tests/live_checks.py -m live -v
"""
import os
import pytest
from app.services import adzuna, greenhouse

pytestmark = pytest.mark.live


@pytest.mark.skipif(not os.getenv("ADZUNA_APP_ID"), reason="needs Adzuna keys")
def test_adzuna_real_response_has_the_fields_we_parse():
    items, total, _ = adzuna.search(os.environ["ADZUNA_APP_ID"], os.environ["ADZUNA_APP_KEY"], "in", "python", "", "", 1, 5)
    assert total > 0 and items
    for job in items:
        assert job["title"] and job["company"] and job["apply_url"].startswith("http")


@pytest.mark.skipif(not os.getenv("GREENHOUSE_TEST_BOARD"), reason="needs a Greenhouse board token")
def test_greenhouse_real_response_has_the_fields_we_parse():
    items, total, _ = greenhouse.search([os.environ["GREENHOUSE_TEST_BOARD"]], "", "", "", 1, 5)
    assert total > 0
    for job in items:
        assert job["title"] and job["apply_url"].startswith("http") and "<" not in job["description"]
