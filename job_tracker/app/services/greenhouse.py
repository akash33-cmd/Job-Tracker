"""Real jobs from public Greenhouse job boards (https://developers.greenhouse.io/job-board.html).

No API key is needed: any company that hosts its careers page on Greenhouse exposes a public JSON feed.
Set GREENHOUSE_BOARDS to a comma-separated list of board tokens (the last part of
boards.greenhouse.io/<token>). Applications are finished on the employer's own page.
"""
import html
import re
from datetime import datetime, timezone

import requests

from . import cache

BASE_URL = "https://boards-api.greenhouse.io/v1/boards"


class BoardError(Exception):
    """Raised when no board could be loaded. The message never contains private data."""


def _clean(text):
    # Greenhouse returns HTML that is itself HTML-escaped, so unescape, strip tags, unescape again.
    text = html.unescape(text or "")
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", text).strip()


def _days_ago(updated):
    try:
        posted = datetime.fromisoformat(updated.replace("Z", "+00:00"))
        return max((datetime.now(timezone.utc) - posted).days, 0)
    except (AttributeError, ValueError):
        return 0


def _job_type(title):
    return "Internship" if "intern" in title.lower() else "Full-time"


def _to_job(token, company, raw):
    title = _clean(raw.get("title"))
    department = [d.get("name") for d in raw.get("departments") or [] if d.get("name")]
    return {
        "id": f"gh-{token}-{raw.get('id')}",
        "title": title,
        "company": company,
        "location": _clean((raw.get("location") or {}).get("name")) or "Not listed",
        "job_type": _job_type(title),
        "salary": "",
        "tags": department[:3],
        "description": _clean(raw.get("content"))[:4000],
        "days_ago": _days_ago(raw.get("updated_at")),
        "apply_url": raw.get("absolute_url") or "",
    }


def _get_json(url, params=None):
    try:
        reply = requests.get(url, params=params, timeout=8)
        reply.raise_for_status()
        return reply.json()
    except (requests.RequestException, ValueError):
        raise BoardError("Greenhouse request failed") from None


def _board_jobs(token, ttl):
    key = "greenhouse:" + token
    hit = cache.get(key)
    if hit is not None:
        return hit
    name = (_get_json(f"{BASE_URL}/{token}") or {}).get("name") or token.replace("-", " ").title()
    data = _get_json(f"{BASE_URL}/{token}/jobs", {"content": "true"})
    jobs = [_to_job(token, name, raw) for raw in data.get("jobs", [])]
    cache.set(key, jobs, ttl)
    return jobs


def all_jobs(tokens, ttl=600):
    """Every job on the configured boards (cached). Raises BoardError only if no board could be loaded."""
    jobs, failures = [], 0
    for token in tokens:
        try:
            jobs.extend(_board_jobs(token, ttl))
        except BoardError:
            failures += 1
    if tokens and failures == len(tokens):
        raise BoardError("No job board could be loaded")
    return jobs


def search(tokens, what, where, job_type, page, per_page, ttl=600):
    jobs = all_jobs(tokens, ttl)

    words = [w for w in what.lower().split() if w]
    haystack = lambda j: " ".join([j["title"], j["company"], " ".join(j["tags"])]).lower()
    jobs = [j for j in jobs if all(w in haystack(j) for w in words)]
    if where:
        jobs = [j for j in jobs if where.lower() in j["location"].lower()]
    if job_type:
        jobs = [j for j in jobs if j["job_type"] == job_type]
    jobs.sort(key=lambda j: (j["days_ago"], j["company"], j["title"]))
    total = len(jobs)
    start = (page - 1) * per_page
    return jobs[start:start + per_page], total, max(-(-total // per_page), 1)
