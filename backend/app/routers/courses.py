from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from ..deps import get_client
from ..clients.fityun import FityunClient
from ..storage.video_cache import PreviewNotFound, video_cache

router = APIRouter(tags=["courses"])

@router.get("/month")
def month(startdate: str = Query(..., description="YYYY-MM-DD"), schedule_type: int = Query(1), branchid: Optional[str] = Query(default=None), client: FityunClient = Depends(get_client)):
    return {"info": client.getmonth(startdate, schedule_type, branchid=branchid)}

@router.get("/day")
def day(date: str = Query(..., description="YYYY-MM-DD"), is_appoint: int = Query(0), tagname: str = Query(""), teacherid: int = Query(-1), classroomid: int = Query(-1), branchid: Optional[str] = Query(default=None), client: FityunClient = Depends(get_client)):
    return {"info": client.dailyschedules(date, is_appoint, tagname, teacherid, classroomid, branchid=branchid)}

@router.get("/course/{scheduleid}")
def course(scheduleid: str, branchid: Optional[str] = Query(default=None), client: FityunClient = Depends(get_client)):
    return {"info": client.scheduleappointinfo(scheduleid, branchid=branchid)}


@router.get("/course/{scheduleid}/preview")
def course_preview(scheduleid: str, branchid: Optional[str] = Query(default=None), client: FityunClient = Depends(get_client)):
    try:
        path = video_cache.get(client, scheduleid, branchid)
    except PreviewNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type="video/mp4", filename="course-preview.mp4",
                        content_disposition_type="inline", headers={"Cache-Control": "private, no-store"})


@router.get("/course/{scheduleid}/preview/cached/{version}")
def cached_preview(scheduleid: str, version: str, branchid: Optional[str] = Query(default=None), client: FityunClient = Depends(get_client)):
    try:
        path = video_cache.cached(client, scheduleid, version, branchid)
    except PreviewNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type="video/mp4", filename="course-preview.mp4",
                        content_disposition_type="inline", headers={"Cache-Control": "private, no-store"})


