"""Live job search through the Adzuna API (https://developer.adzuna.com).

The app_id and app_key stay on the server and are never sent to the browser.
Results are cached (see services/cache.py) to save your free API quota.
"""
import html
import json
import math
import re
from datetime import datetime, timezone

import requests

from . import cache

BASE_URL = "https://api.adzuna.com/v1/api/jobs"


class AdzunaError(Exception):
    """Raised for any failure. The message never contains the API key."""


def _clean(text):
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def _salary(low, high, predicted):
    values = [v for v in (low, high) if v]
    if not values:
        return ""
    fmt = lambda v: f"{v / 100000:.1f}".rstrip("0").rstrip(".")
    low_s, high_s = fmt(min(values)), fmt(max(values))
    text = f"₹{low_s} LPA" if low_s == high_s else f"₹{low_s} - ₹{high_s} LPA"
    return text + (" (estimated)" if str(predicted) == "1" else "")


def _days_ago(created):
    try:
        posted = datetime.fromisoformat(created.replace("Z", "+00:00"))
        return max((datetime.now(timezone.utc) - posted).days, 0)
    except (AttributeError, ValueError):
        return 0


def _to_job(raw):
    title = _clean(raw.get("title"))
    contract_time = raw.get("contract_time")
    if "intern" in title.lower():
        job_type = "Internship"
    elif contract_time == "full_time":
        job_type = "Full-time"
    elif contract_time == "part_time":
        job_type = "Part-time"
    else:
        job_type = "Job"
    category = (raw.get("category") or {}).get("label")
    return {
        "id": f"adz-{raw.get('id')}",
        "title": title,
        "company": _clean((raw.get("company") or {}).get("display_name")) or "Company not listed",
        "location": _clean((raw.get("location") or {}).get("display_name")) or "India",
        "job_type": job_type,
        "salary": _salary(raw.get("salary_min"), raw.get("salary_max"), raw.get("salary_is_predicted")),
        "tags": [category] if category else [],
        "description": _clean(raw.get("description")),
        "days_ago": _days_ago(raw.get("created")),
        "apply_url": raw.get("redirect_url") or "",
    }


def search(app_id, app_key, country, what, where, job_type, page, per_page, ttl=600, what_or=""):
    cache_key = "adzuna:" + json.dumps([country, what, what_or, where, job_type, page, per_page])
    hit = cache.get(cache_key)
    if hit:
        return hit["items"], hit["total"], hit["pages"]

    params = {"app_id": app_id, "app_key": app_key, "results_per_page": per_page,
              "sort_by": "date", "content-type": "application/json"}
    words = f"{what} intern".strip() if job_type == "Internship" else what
    if words:
        params["what"] = words
    if what_or:
        params["what_or"] = what_or  # any of these words (used for skills matching)
    if where:
        params["where"] = where
    if job_type == "Full-time":
        params["full_time"] = 1
    try:
        reply = requests.get(f"{BASE_URL}/{country}/search/{page}", params=params, timeout=8)
        reply.raise_for_status()
        data = reply.json()
    except (requests.RequestException, ValueError):
        raise AdzunaError("Adzuna request failed") from None

    total = int(data.get("count") or 0)
    items = [_to_job(item) for item in data.get("results", [])]
    pages = max(math.ceil(total / per_page), 1)
    cache.set(cache_key, {"items": items, "total": total, "pages": pages}, ttl)
    return items, total, pages
