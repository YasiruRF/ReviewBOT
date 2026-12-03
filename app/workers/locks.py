import logging
import threading
from collections.abc import Generator
from contextlib import contextmanager

import redis

logger = logging.getLogger(__name__)

_LOCAL_LOCK_GUARD = threading.Lock()
_LOCAL_ACTIVE_KEYS: set[str] = set()


class DistributedLockManager:
    """
    Prevents multiple workers from reviewing the same PR/commit concurrently.
    Uses Redis SET NX EX in production, falling back to an in-process lock
    when Redis is unavailable (e.g., local eager mode or unit tests).
    """

    def __init__(self, redis_url: str | None = None, ttl_seconds: int = 180) -> None:
        self._redis_url = redis_url
        self._ttl_seconds = ttl_seconds
        self._redis_client: redis.Redis | None = None
        if redis_url:
            try:
                client = redis.Redis.from_url(redis_url, socket_connect_timeout=1, socket_timeout=1)
                client.ping()
                self._redis_client = client
            except Exception:
                logger.debug("Redis unavailable for lock manager; using local in-process lock fallback.")

    @contextmanager
    def acquire(self, lock_key: str) -> Generator[bool, None, None]:
        full_key = f"reviewbot:lock:{lock_key}"
        if self._redis_client is not None:
            lock = self._redis_client.lock(full_key, timeout=self._ttl_seconds, blocking=False)
            acquired = bool(lock.acquire(blocking=False))
            try:
                yield acquired
            finally:
                if acquired:
                    try:
                        lock.release()
                    except Exception:
                        pass
            return

        with _LOCAL_LOCK_GUARD:
            if full_key in _LOCAL_ACTIVE_KEYS:
                acquired = False
            else:
                _LOCAL_ACTIVE_KEYS.add(full_key)
                acquired = True
        try:
            yield acquired
        finally:
            if acquired:
                with _LOCAL_LOCK_GUARD:
                    _LOCAL_ACTIVE_KEYS.discard(full_key)
