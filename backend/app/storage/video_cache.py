"""Disk-backed preview cache; freshness is checked against live course details."""

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from threading import Lock
from uuid import uuid4
from urllib.parse import urlsplit

import httpx

from ..clients.fityun import FityunError
from ..config import WORK_SPACE, settings
from ..locales.loader import t

logger = logging.getLogger(__name__)


class PreviewNotFound(Exception):
    pass


class VideoCache:
    TTL = 2 * 24 * 60 * 60
    MAX_BYTES = 512 * 1024 * 1024

    def __init__(self, directory=None, clock=time.time):
        self.directory = Path(directory or Path(WORK_SPACE) / "cache" / "previews")
        self.clock = clock
        self._locks = [Lock() for _ in range(64)]
        self._cleanup_lock = Lock()
        self._last_cleanup = float("-inf")

    def _cleanup(self):
        if not self._cleanup_lock.acquire(blocking=False):
            return
        try:
            now = self.clock()
            if now - self._last_cleanup < 3600:
                return
            self._last_cleanup = now
            for path in self.directory.glob("*"):
                try:
                    if path.is_file() and now - path.stat().st_mtime >= self.TTL:
                        path.unlink(missing_ok=True)
                except OSError:
                    # Windows may keep a file open while FileResponse sends it.
                    pass
        finally:
            self._cleanup_lock.release()

    def get(self, client, scheduleid, branchid=None):
        self._cleanup()
        branchid = branchid or client.session.branchid
        identity = json.dumps([str(client.session.orgid), str(branchid), str(scheduleid)])
        key = hashlib.sha256(identity.encode()).hexdigest()
        with self._locks[int(key[:8], 16) % len(self._locks)]:
            # Always fetch fresh details, even when the video is already cached.
            course = client.scheduleappointinfo(scheduleid, branchid=branchid).get("course") or {}
            url = str(course.get("video_url") or "").strip()
            if str(course.get("has_video")) != "1" or not url:
                raise PreviewNotFound(t("preview.not_found"))
            parsed = urlsplit(url)
            # Only accept upstream Tencent VOD media, never an arbitrary download URL.
            if parsed.scheme != "https" or not (parsed.hostname or "").endswith(".vod-qcloud.com") or parsed.username or parsed.password or parsed.port not in (None, 443):
                raise FityunError(t("preview.invalid_url"))
            self.directory.mkdir(parents=True, exist_ok=True)
            metadata_path = self.directory / f"{key}.json"
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                metadata = {}
            version = hashlib.sha256(url.encode()).hexdigest()
            path = self.directory / f"{key}-{version}.mp4"
            if (metadata.get("url") == url
                    and 0 <= self.clock() - metadata.get("created_at", 0) < self.TTL
                    and path.is_file() and path.stat().st_size > 0):
                return path
            temporary = self.directory / f"{key}-{uuid4().hex}.part"
            metadata_temp = temporary.with_suffix(".json.tmp")
            try:
                # Stream to disk so large previews do not occupy application memory.
                # Do not forward the user's session headers to the media host.
                with httpx.Client(timeout=httpx.Timeout(120, connect=15), verify=settings.httpx_verify) as http:
                    with http.stream("GET", url) as response:
                        response.raise_for_status()
                        content_type = response.headers.get("content-type", "video/mp4").split(";")[0]
                        if not (content_type.startswith("video/") or content_type == "application/octet-stream"):
                            raise ValueError("Unexpected preview content type")
                        size = 0
                        with temporary.open("wb") as target:
                            for chunk in response.iter_bytes(256 * 1024):
                                size += len(chunk)
                                if size > self.MAX_BYTES:
                                    raise ValueError("Preview exceeds download limit")
                                target.write(chunk)
                        if not size:
                            raise ValueError("Empty preview response")
                metadata_temp.write_text(json.dumps({"url": url, "created_at": self.clock()}), encoding="utf-8")
                os.replace(temporary, path)
                os.replace(metadata_temp, metadata_path)
                return path
            except (httpx.HTTPError, OSError, ValueError) as exc:
                # Signed URLs may contain credentials; do not log the URL.
                logger.warning(t("preview.download_log", error_type=type(exc).__name__))
                raise FityunError(t("preview.download_failed")) from exc
            finally:
                temporary.unlink(missing_ok=True)
                metadata_temp.unlink(missing_ok=True)

    def cached(self, client, scheduleid, version, branchid=None):
        """Serve a prepared resource without downloading it a second time."""
        branchid = branchid or client.session.branchid
        identity = json.dumps([str(client.session.orgid), str(branchid), str(scheduleid)])
        key = hashlib.sha256(identity.encode()).hexdigest()
        try:
            metadata = json.loads((self.directory / f"{key}.json").read_text(encoding="utf-8"))
            current = hashlib.sha256(metadata["url"].encode()).hexdigest()
            if current != version or not 0 <= self.clock() - metadata["created_at"] < self.TTL:
                raise ValueError("Expired or superseded video")
            path = self.directory / f"{key}-{current}.mp4"
            if not path.is_file() or not path.stat().st_size:
                raise ValueError("Missing video")
            return path
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise PreviewNotFound(t("preview.cache_missing")) from exc


video_cache = VideoCache()
