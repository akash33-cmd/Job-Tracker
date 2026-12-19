"""A small TTL cache that works with one process (memory) or many servers (Redis).

Values must be JSON-serialisable. Any cache failure is treated as a miss, so a Redis outage
slows the app down but never breaks it.
"""
import json
import threading
import time

MAX_MEMORY_ITEMS = 500
_lock = threading.Lock()
_memory = {}
_redis = None


def init_cache(redis_url=""):
    global _redis
    _redis = None
    if redis_url:
        try:
            import redis
            _redis = redis.Redis.from_url(redis_url, socket_timeout=2, socket_connect_timeout=2)
        except Exception:  # missing package or bad URL: fall back to memory
            _redis = None


def reset():
    with _lock:
        _memory.clear()


def get(key):
    try:
        if _redis is not None:
            raw = _redis.get("jt:" + key)
            return json.loads(raw) if raw else None
        with _lock:
            hit = _memory.get(key)
            if hit and hit[0] > time.time():
                return hit[1]
            _memory.pop(key, None)
    except Exception:
        return None
    return None


def set(key, value, ttl):
    try:
        if _redis is not None:
            _redis.setex("jt:" + key, ttl, json.dumps(value))
            return
        with _lock:
            if len(_memory) >= MAX_MEMORY_ITEMS:
                now = time.time()
                for stale in [k for k, (exp, _) in _memory.items() if exp <= now]:
                    del _memory[stale]
                while len(_memory) >= MAX_MEMORY_ITEMS:
                    _memory.pop(next(iter(_memory)))
            _memory[key] = (time.time() + ttl, value)
    except Exception:
        pass
