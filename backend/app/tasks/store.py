"""Persistence for scheduled bookings.

Mirrors ``session_store``: two interchangeable back-ends expose the same dict-based
API, so the scheduler and the HTTP layer never care where tasks live.

* InMemoryTaskStore -- process-local, used by tests.
* DatabaseTaskStore -- SQLAlchemy (SQLite by default), so tasks survive a restart
  and are shared across worker processes.

Ownership is ``(orgid, userid)`` rather than the rotating session token: a user who
re-logs-in before the trigger time still gets their task executed.

All instants are **naive UTC** internally; ``to_utc()`` accepts an aware value as-is
and treats a naive value as server-local time (the frontend sends UTC ISO strings).
"""

import itertools
import json
import logging
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import func

from ..config import settings

logger = logging.getLogger(__name__)

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_SUCCESS = "success"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"

_FIELDS = (
    "orgid",
    "userid",
    "branchid",
    "username",
    "scheduleid",
    "cardid",
    "cardname",
    "projectname",
    "teachername",
    "course_date",
    "date_num",
    "ammount",
    "price",
    "remarks",
    "max_attempts",
    "retry_seconds",
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_utc(value) -> datetime:
    """Normalise an incoming datetime to naive UTC."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.astimezone()
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class BaseTaskStore:
    """Shared behaviour: field validation + result serialisation."""

    def _prepare(self, fields: dict) -> dict:
        run_at = to_utc(fields["run_at"])
        now = utcnow()
        if run_at < now - timedelta(seconds=5):
            raise ValueError("预约时间已过，请重新选择")
        if run_at > now + timedelta(days=settings.task_max_lead_days):
            raise ValueError(
                "预约时间不能超过提前 %d 天" % settings.task_max_lead_days,
            )
        task = {key: fields.get(key) for key in _FIELDS}
        task["date_num"] = int(task.get("date_num") or 1)
        task["ammount"] = float(task.get("ammount") or 1)
        task["max_attempts"] = int(
            task.get("max_attempts") or settings.task_max_attempts
        )
        task["retry_seconds"] = float(
            task.get("retry_seconds") or settings.task_retry_seconds
        )
        task["branchid"] = str(task.get("branchid") or settings.default_branchid)
        task["price"] = str(task.get("price") or "")
        task["remarks"] = str(task.get("remarks") or "")
        task["run_at"] = run_at
        task["next_run_at"] = run_at
        task["status"] = STATUS_PENDING
        task["attempts"] = 0
        task["appointid"] = ""
        task["last_error"] = ""
        task["result"] = {}
        return task


class InMemoryTaskStore(BaseTaskStore):
    def __init__(self):
        self._lock = threading.RLock()
        self._rows = {}
        self._ids = itertools.count(1)

    def create(self, fields: dict) -> dict:
        task = self._prepare(fields)
        task["id"] = next(self._ids)
        task["created_at"] = task["updated_at"] = utcnow()
        with self._lock:
            self._rows[task["id"]] = dict(task)
            return dict(task)

    def get(self, task_id) -> dict:
        with self._lock:
            row = self._rows.get(int(task_id))
            return dict(row) if row else None

    def list_for_user(self, orgid, userid, limit=50) -> list:
        with self._lock:
            rows = [
                dict(r)
                for r in self._rows.values()
                if r["orgid"] == str(orgid) and r["userid"] == str(userid)
            ]
        rows.sort(
            key=lambda r: (r["status"] != STATUS_PENDING, r["run_at"]), reverse=False
        )
        return rows[:limit]

    def claim_due(self, now=None, limit=8) -> list:
        now = now or utcnow()
        claimed = []
        with self._lock:
            ready = [
                r
                for r in self._rows.values()
                if r["status"] == STATUS_PENDING and r["next_run_at"] <= now
            ]
            ready.sort(key=lambda r: r["next_run_at"])
            for row in ready[:limit]:
                row["status"] = STATUS_RUNNING
                row["updated_at"] = utcnow()
                claimed.append(dict(row))
        return claimed

    def _mutate(self, task_id, **changes) -> dict:
        with self._lock:
            row = self._rows.get(int(task_id))
            if row is None:
                return None
            row.update(changes)
            row["updated_at"] = utcnow()
            return dict(row)

    def finish_success(self, task_id, result: dict) -> dict:
        return self._mutate(
            task_id,
            status=STATUS_SUCCESS,
            result=result or {},
            appointid=str((result or {}).get("appointid", "")),
            last_error="",
        )

    def finish_retry(self, task_id, error: str, next_run_at: datetime) -> dict:
        with self._lock:
            row = self._rows.get(int(task_id))
            if row is None:
                return None
            row["attempts"] += 1
            exhausted = row["attempts"] >= row["max_attempts"]
            row["status"] = STATUS_FAILED if exhausted else STATUS_PENDING
            row["next_run_at"] = next_run_at
            row["last_error"] = error
            row["updated_at"] = utcnow()
            return dict(row)

    def cancel(self, task_id, orgid, userid) -> bool:
        with self._lock:
            row = self._rows.get(int(task_id))
            if (
                row is None
                or row["orgid"] != str(orgid)
                or row["userid"] != str(userid)
            ):
                return False
            if row["status"] not in (STATUS_PENDING, STATUS_RUNNING):
                return False
            row["status"] = STATUS_CANCELLED
            row["updated_at"] = utcnow()
            return True

    def requeue_orphans(self, now=None) -> int:
        now = now or utcnow()
        moved = 0
        with self._lock:
            for row in self._rows.values():
                if row["status"] == STATUS_RUNNING:
                    row["status"] = STATUS_PENDING
                    row["next_run_at"] = max(row["next_run_at"], now)
                    moved += 1
        return moved

    def stats(self) -> dict:
        with self._lock:
            out = {
                STATUS_PENDING: 0,
                STATUS_RUNNING: 0,
                STATUS_SUCCESS: 0,
                STATUS_FAILED: 0,
                STATUS_CANCELLED: 0,
            }
            for row in self._rows.values():
                out[row["status"]] = out.get(row["status"], 0) + 1
            return out


class DatabaseTaskStore(BaseTaskStore):
    def __init__(self, url=None):
        from ..storage import database
        from ..models import BookingTaskRecord

        self._url = url or settings.database_url
        self._engine = database.make_engine(self._url)
        self._Session = database.make_sessionmaker(self._engine)
        database.Base.metadata.create_all(bind=self._engine)
        self._Record = BookingTaskRecord

    # -- helpers ---------------------------------------------------------
    def _to_dict(self, rec) -> dict:
        return {
            "id": rec.id,
            "orgid": rec.orgid,
            "userid": rec.userid,
            "branchid": rec.branchid,
            "username": rec.username,
            "scheduleid": rec.scheduleid,
            "cardid": rec.cardid,
            "cardname": rec.cardname,
            "projectname": rec.projectname,
            "teachername": rec.teachername,
            "course_date": rec.course_date,
            "date_num": rec.date_num,
            "ammount": rec.ammount,
            "price": rec.price,
            "remarks": rec.remarks,
            "run_at": rec.run_at,
            "next_run_at": rec.next_run_at,
            "status": rec.status,
            "attempts": rec.attempts,
            "max_attempts": rec.max_attempts,
            "retry_seconds": rec.retry_seconds,
            "appointid": rec.appointid,
            "last_error": rec.last_error,
            "result": json.loads(rec.result_json) if rec.result_json else {},
            "created_at": rec.created_at,
            "updated_at": rec.updated_at,
        }

    def _write(self, db, rec, **changes):
        for key, value in changes.items():
            setattr(rec, key, value)
        rec.updated_at = utcnow()
        db.commit()
        db.refresh(rec)
        return self._to_dict(rec)

    # -- API -------------------------------------------------------------
    def create(self, fields: dict) -> dict:
        task = self._prepare(fields)
        with self._Session() as db:
            rec = self._Record(
                orgid=str(task["orgid"]),
                userid=str(task["userid"]),
                branchid=task["branchid"],
                username=task.get("username") or "",
                scheduleid=str(task["scheduleid"]),
                cardid=str(task["cardid"]),
                cardname=task.get("cardname") or "",
                projectname=task.get("projectname") or "",
                teachername=task.get("teachername") or "",
                course_date=task.get("course_date") or "",
                date_num=task["date_num"],
                ammount=task["ammount"],
                price=task["price"],
                remarks=task["remarks"],
                run_at=task["run_at"],
                next_run_at=task["next_run_at"],
                status=STATUS_PENDING,
                attempts=0,
                max_attempts=task["max_attempts"],
                retry_seconds=task["retry_seconds"],
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            out = self._to_dict(rec)
        return out

    def get(self, task_id) -> dict:
        with self._Session() as db:
            rec = db.query(self._Record).filter_by(id=int(task_id)).first()
            return self._to_dict(rec) if rec else None

    def list_for_user(self, orgid, userid, limit=50) -> list:
        with self._Session() as db:
            rows = (
                db.query(self._Record)
                .filter_by(orgid=str(orgid), userid=str(userid))
                .order_by(self._Record.id.desc())
                .limit(int(limit))
                .all()
            )
            return [self._to_dict(r) for r in rows]

    def claim_due(self, now=None, limit=8) -> list:
        now = now or utcnow()
        claimed = []
        with self._Session() as db:
            candidates = (
                db.query(self._Record.id)
                .filter(
                    self._Record.status == STATUS_PENDING,
                    self._Record.next_run_at <= now,
                )
                .order_by(self._Record.next_run_at)
                .limit(int(limit))
                .all()
            )
            for (task_id,) in candidates:
                moved = (
                    db.query(self._Record)
                    .filter_by(id=task_id, status=STATUS_PENDING)
                    .update(
                        {
                            self._Record.status: STATUS_RUNNING,
                            self._Record.updated_at: now,
                        }
                    )
                )
                db.commit()
                if moved:
                    rec = db.query(self._Record).filter_by(id=task_id).first()
                    if rec is not None:
                        claimed.append(self._to_dict(rec))
        return claimed

    def finish_success(self, task_id, result: dict) -> dict:
        with self._Session() as db:
            rec = db.query(self._Record).filter_by(id=int(task_id)).first()
            if rec is None:
                return None
            return self._write(
                db,
                rec,
                status=STATUS_SUCCESS,
                appointid=str((result or {}).get("appointid", "")),
                result_json=json.dumps(result or {}, ensure_ascii=False),
                last_error="",
            )

    def finish_retry(self, task_id, error: str, next_run_at: datetime) -> dict:
        with self._Session() as db:
            rec = db.query(self._Record).filter_by(id=int(task_id)).first()
            if rec is None:
                return None
            attempts = (rec.attempts or 0) + 1
            return self._write(
                db,
                rec,
                attempts=attempts,
                status=(
                    STATUS_FAILED if attempts >= rec.max_attempts else STATUS_PENDING
                ),
                next_run_at=next_run_at,
                last_error=str(error)[:500],
            )

    def cancel(self, task_id, orgid, userid) -> bool:
        with self._Session() as db:
            moved = (
                db.query(self._Record)
                .filter(
                    self._Record.id == int(task_id),
                    self._Record.orgid == str(orgid),
                    self._Record.userid == str(userid),
                    self._Record.status.in_((STATUS_PENDING, STATUS_RUNNING)),
                )
                .update(
                    {
                        self._Record.status: STATUS_CANCELLED,
                        self._Record.updated_at: utcnow(),
                    }
                )
            )
            db.commit()
        return bool(moved)

    def requeue_orphans(self, now=None) -> int:
        now = now or utcnow()
        with self._Session() as db:
            rows = db.query(self._Record).filter_by(status=STATUS_RUNNING).all()
            for rec in rows:
                rec.status = STATUS_PENDING
                rec.next_run_at = max(rec.next_run_at, now)
                rec.updated_at = now
            db.commit()
            return len(rows)

    def stats(self) -> dict:
        out = {
            STATUS_PENDING: 0,
            STATUS_RUNNING: 0,
            STATUS_SUCCESS: 0,
            STATUS_FAILED: 0,
            STATUS_CANCELLED: 0,
        }
        with self._Session() as db:
            rows = (
                db.query(self._Record.status, func.count(self._Record.id))
                .group_by(self._Record.status)
                .all()
            )
            for status, count in rows:
                out[status] = count
        return out


def create_task_store():
    backend = (settings.session_backend or "database").lower()
    if backend == "memory":
        logger.info("Task store: in-memory")
        return InMemoryTaskStore()
    try:
        store = DatabaseTaskStore()
        logger.info("Task store: database (%s)", store._url.split("://", 1)[0])
        return store
    except Exception as exc:  # pragma: no cover - defensive
        logger.error("DB task store failed (%s); falling back to memory", exc)
        return InMemoryTaskStore()


tasks = create_task_store()
