"""Background worker that fires scheduled bookings at the user-chosen time.

The trigger time is picked by the user in the UI (not derived from
``date_time_limit``); the worker only decides when to start trying. Because the
opening moment is contended, a failure is retried every ``retry_seconds`` until
``max_attempts`` is reached, then the task turns ``failed`` and keeps the error.
"""

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from . import store as task_store_module
from ..config import settings
from ..clients.fityun import FityunClient
from ..storage.session_store import store
from .store import utcnow

logger = logging.getLogger(__name__)


def run_booking(task, session):
    """Default executor: replay the booking chain exactly like a manual click."""
    client = FityunClient(session)
    try:
        return client.book(
            scheduleid=task["scheduleid"],
            cardid=task["cardid"],
            date_num=task["date_num"],
            ammount=task["ammount"],
            price=task["price"] or None,
            remarks=task["remarks"],
            course_date=task["course_date"],
            branchid=task["branchid"],
        )
    finally:
        client.close()


class BookingScheduler:
    """Polls the task store and executes whatever is due."""

    def __init__(
        self,
        tasks=None,
        sessions=None,
        runner=None,
        poll_interval=None,
        workers=None,
        enabled=None,
    ):
        self.tasks = tasks if tasks is not None else task_store_module.tasks
        self.sessions = sessions if sessions is not None else store
        self.runner = runner or run_booking
        self.poll_interval = poll_interval or settings.task_poll_interval
        self.workers = workers or settings.task_workers
        self.enabled = settings.scheduler_enabled if enabled is None else enabled
        self._stop = threading.Event()
        self._thread = None
        self._pool = None

    def start(self):
        if self._thread is not None:
            return self
        if not self.enabled:
            logger.info("定时预约调度器已禁用 (SCHEDULER_ENABLED=false)")
            return self
        orphans = self.tasks.requeue_orphans()
        if orphans:
            logger.info("恢复中断的预约任务: %d", orphans)
        self._stop.clear()
        self._pool = ThreadPoolExecutor(
            max_workers=self.workers, thread_name_prefix="booker"
        )
        self._thread = threading.Thread(
            target=self._loop, name="booking-scheduler", daemon=True
        )
        self._thread.start()
        logger.info(
            "定时预约调度器已启动 (poll=%.2fs, workers=%d)",
            self.poll_interval,
            self.workers,
        )
        return self

    def stop(self, timeout=3.0):
        self._stop.set()
        thread, pool = self._thread, self._pool
        self._thread = self._pool = None
        if thread is not None:
            thread.join(timeout)
        if pool is not None:
            pool.shutdown(wait=False)

    @property
    def running(self):
        return self._thread is not None

    def _loop(self):
        while not self._stop.wait(self.poll_interval):
            try:
                self.tick()
            except Exception:  # pragma: no cover - defensive
                logger.exception("定时预约轮询失败")

    def tick(self, now=None):
        """Claim every due task and hand it to the pool. Returns how many fired."""
        now = now or utcnow()
        due = self.tasks.claim_due(now, limit=self.workers * 2)
        for task in due:
            if self._pool is not None:
                self._pool.submit(self.execute, task, now)
            else:
                self.execute(task, now)
        return len(due)

    def execute(self, task, now=None):
        now = now or utcnow()
        session = self.sessions.get_by_user(task["orgid"], task["userid"])
        if session is None:
            error = "会话无效或已过期，请重新登录后重建任务"
        else:
            try:
                result = self.runner(task, session)
            except Exception as exc:
                logger.warning("?? %s ????: %s", task["id"], exc)
                error = str(exc) or exc.__class__.__name__
            else:
                return self.tasks.finish_success(task["id"], result or {})
        delay = max(
            0.2, float(task.get("retry_seconds") or settings.task_retry_seconds)
        )
        return self.tasks.finish_retry(
            task["id"], error, now + timedelta(seconds=delay)
        )


scheduler = BookingScheduler()

