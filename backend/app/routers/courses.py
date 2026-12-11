from typing import Optional
from fastapi import APIRouter, Depends, Query
from ..deps import get_client
from ..clients.fityun import FityunClient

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


