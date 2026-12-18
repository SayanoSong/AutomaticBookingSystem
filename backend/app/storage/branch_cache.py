"""Organization directory shared between backend workers for one day."""

from ..config import settings
from .redis_cache import JsonCache, redis_client


class BranchCache(JsonCache):
    def __init__(self, client=redis_client):
        super().__init__(client, prefix="booking:branches:v1", ttl=86400,
                         lock_timeout=max(60, settings.request_timeout * 4 + 10),
                         wait_timeout=settings.request_timeout + 2)


branch_cache = BranchCache()
