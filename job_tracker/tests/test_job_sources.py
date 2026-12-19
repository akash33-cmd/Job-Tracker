import requests
from app.services import cache, greenhouse

BOARD = {"name": "Acme Robotics"}
JOBS = {"jobs": [
    {"id": 11, "title": "Software Engineer Intern", "updated_at": "2026-12-18T08:00:00-05:00",
     "location": {"name": "Bengaluru, India"}, "absolute_url": "https://boards.greenhouse.io/acme/jobs/11",
     "departments": [{"name": "Engineering"}], "content": "&lt;p&gt;Build &amp;amp; ship &lt;b&gt;robots&lt;/b&gt;&lt;/p&gt;"},
    {"id": 12, "title": "Staff Designer", "updated_at": "2026-12-01T08:00:00Z",
     "location": {"name": "Remote"}, "absolute_url": "https://boards.greenhouse.io/acme/jobs/12",
     "departments": [], "content": ""},
]}


class Reply:
    def __init__(self, payload): self.payload = payload
    def raise_for_status(self): pass
    def json(self): return self.payload


def fake_get(calls):
    def get(url, params=None, timeout=None):
        calls.append(url)
        return Reply(JOBS if url.endswith("/jobs") else BOARD)
    return get


def test_greenhouse_jobs_are_normalised_and_cleaned(client, monkeypatch):
    client.application.config["GREENHOUSE_BOARDS"] = ["acme"]
    monkeypatch.setattr("app.services.greenhouse.requests.get", fake_get([]))
    data = client.get("/api/jobs").get_json()
    assert data["source"] == "boards" and data["pagination"]["total_items"] == 2
    intern = next(j for j in data["items"] if j["id"] == "gh-acme-11")
    assert intern["company"] == "Acme Robotics" and intern["job_type"] == "Internship"
    assert intern["description"] == "Build & ship robots" and "<" not in intern["description"]
    assert intern["apply_url"].startswith("https://boards.greenhouse.io/")


def test_greenhouse_filters_and_uses_the_cache(client, monkeypatch):
    client.application.config["GREENHOUSE_BOARDS"] = ["acme"]
    calls = []
    monkeypatch.setattr("app.services.greenhouse.requests.get", fake_get(calls))
    assert client.get("/api/jobs?type=Internship").get_json()["pagination"]["total_items"] == 1
    assert client.get("/api/jobs?where=remote").get_json()["items"][0]["title"] == "Staff Designer"
    assert client.get("/api/jobs?what=robotics").get_json()["pagination"]["total_items"] == 2
    assert len(calls) == 2  # one board-name call and one jobs call, then everything came from the cache


def test_greenhouse_failure_falls_back_to_sample(client, monkeypatch):
    client.application.config["GREENHOUSE_BOARDS"] = ["acme"]

    def boom(*args, **kwargs):
        raise requests.ConnectionError("down")

    monkeypatch.setattr("app.services.greenhouse.requests.get", boom)
    data = client.get("/api/jobs").get_json()
    assert data["source"] == "sample" and data["notice"] and data["items"]


def test_cache_expiry_and_bounds(monkeypatch):
    cache.set("k", {"a": 1}, 60)
    assert cache.get("k") == {"a": 1}
    cache.set("gone", 1, -1)
    assert cache.get("gone") is None
    for i in range(cache.MAX_MEMORY_ITEMS + 20):
        cache.set(f"fill{i}", i, 60)
    assert len(cache._memory) <= cache.MAX_MEMORY_ITEMS


def test_cache_survives_a_broken_redis(monkeypatch):
    class Broken:
        def get(self, *a): raise RuntimeError("redis down")
        def setex(self, *a): raise RuntimeError("redis down")
    monkeypatch.setattr(cache, "_redis", Broken())
    cache.set("k", 1, 60)
    assert cache.get("k") is None  # a miss, not a crash
