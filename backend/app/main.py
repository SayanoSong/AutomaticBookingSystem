from contextlib import asynccontextmanager
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.requests import Request

logger = logging.getLogger(__name__)

from .config import settings
from .deps import get_client
from .clients.fityun import FityunClient, FityunError
from .tasks.scheduler import scheduler
from .schemas import BookRequest, LoginRequest, TaskCreate
from .storage.session_store import store
from .tasks.store import tasks as task_store
from .routers.courses import router as courses_router
from .routers.auth import router as auth_router
from .routers.booking import router as booking_router
from .locales.loader import t
from .routers.ai import router as ai_router
from .storage.redis_cache import redis_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler.start()
    try:
        yield
    finally:
        scheduler.stop()
        redis_client.close()


app = FastAPI(title="AutomaticBookingSystem API", version="0.1.0", lifespan=lifespan)
app.include_router(courses_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(booking_router, prefix="/api")
app.include_router(ai_router, prefix="/api")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, settings.wechat_api_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _task_out(row):
    """Convert a task record to JSON-safe API output."""
    result = dict(row)
    for key in ("run_at", "next_run_at", "created_at", "updated_at"):
        value = result.get(key)
        if isinstance(value, datetime):
            result[key] = value.replace(tzinfo=timezone.utc).isoformat()
    return result


@app.exception_handler(FityunError)
async def fityun_error_handler(request: Request, exc: FityunError):
    logger.error("第三方服务请求失败: %s", exc, exc_info=exc)
    return JSONResponse(status_code=502, content={"detail": t("upstream_failed")})


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "active_sessions": store.count(),
        "scheduler_running": scheduler.running,
        "tasks": task_store.stats(),
    }


@app.get("/api/tasks")
def list_tasks(
    limit: int = Query(50, ge=1, le=200), client: FityunClient = Depends(get_client)
):
    # Return current user tasks and global scheduler counters.
    s = client.session
    rows = task_store.list_for_user(s.orgid, s.userid, limit=limit)
    return {"info": [_task_out(r) for r in rows], "stats": task_store.stats()}


@app.post("/api/tasks", status_code=201)
def create_task(body: TaskCreate, client: FityunClient = Depends(get_client)):
    s = client.session
    clash = [
        r
        for r in task_store.list_for_user(s.orgid, s.userid, limit=200)
        if r["status"] in ("pending", "running")
        and str(r["scheduleid"]) == str(body.scheduleid)
    ]
    if clash:
        raise HTTPException(
            status_code=409,
            detail="课程已经存在待执行预约任务 #%s，请先取消已有任务" % clash[0]["id"],
        )
    try:
        row = task_store.create(
            {
                "orgid": s.orgid,
                "userid": s.userid,
                "branchid": body.branchid or s.branchid,
                "username": s.username,
                "scheduleid": body.scheduleid,
                "cardid": body.cardid,
                "cardname": body.cardname,
                "projectname": body.projectname,
                "teachername": body.teachername,
                "course_date": body.course_date,
                "date_num": body.date_num,
                "ammount": body.ammount,
                "price": body.price,
                "remarks": body.remarks,
                "max_attempts": body.max_attempts,
                "retry_seconds": body.retry_seconds,
                "run_at": body.run_at,
            }
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"info": _task_out(row)}


@app.delete("/api/tasks/{task_id}")
def cancel_task(task_id: int, client: FityunClient = Depends(get_client)):
    s = client.session
    if not task_store.cancel(task_id, s.orgid, s.userid):
        raise HTTPException(
            status_code=404,
            detail=t("task_not_found"),
        )
    return {"status": "ok"}
