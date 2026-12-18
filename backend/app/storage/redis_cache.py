"""Shared JSON cache with bounded distributed locking and fail-open reads."""

import hashlib
import json
import logging

from redis import Redis
from redis.exceptions import RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry

from ..config import settings
from ..locales.loader import t

logger = logging.getLogger(__name__)


class JsonCache:
    def __init__(self, client, prefix, ttl, lock_timeout=60, wait_timeout=20):
        self.client = client
        self.prefix = prefix
        self.ttl = ttl
        self.lock_timeout = lock_timeout
        self.wait_timeout = wait_timeout

    def _read(self, key):
        raw = self.client.get(key)
        if raw is None:
            return None
        try:
            value = json.loads(raw)
            if isinstance(value, dict):
                return value
        except (ValueError, TypeError, UnicodeError):
            pass
        return None

    def _warn(self, exc):
        logger.warning(t("cache.redis_failed", error_type=type(exc).__name__))

    def get(self, identity, load):
        key = f"{self.prefix}:{hashlib.sha256(str(identity).encode('utf-8')).hexdigest()}"
        lock = None
        acquired = False
        try:
            value = self._read(key)
            if value is not None:
                return value
            lock = self.client.lock(f"{key}:lock", timeout=self.lock_timeout,
                                    blocking_timeout=self.wait_timeout)
            acquired = lock.acquire()
            if acquired:
                value = self._read(key)
                if value is not None:
                    self._release(lock)
                    return value
        except RedisError as exc:
            self._warn(exc)
            if acquired:
                self._release(lock)
            return load()
        if not acquired:
            return load()
        try:
            # Upstream exceptions propagate; failed refreshes are never cached.
            value = load()
            try:
                if lock.owned():
                    self.client.set(key, json.dumps(value, ensure_ascii=False), ex=self.ttl)
            except RedisError as exc:
                self._warn(exc)
            return value
        finally:
            self._release(lock)

    def _release(self, lock):
        try:
            lock.release()
        except RedisError as exc:
            self._warn(exc)


redis_client = Redis.from_url(
    settings.redis_url.get_secret_value(), decode_responses=True,
    socket_connect_timeout=1, socket_timeout=1, max_connections=32,
    retry=Retry(NoBackoff(), 0),
)
