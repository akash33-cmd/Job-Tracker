"""One definition of "today", in the app's own time zone (default India), not the server's (usually UTC)."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _zone():
    try:
        return ZoneInfo(os.getenv("APP_TIMEZONE", "Asia/Kolkata"))
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def today():
    return datetime.now(_zone()).date()
