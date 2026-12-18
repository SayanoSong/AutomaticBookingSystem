from typing import Optional
from fastapi import APIRouter, Depends, Query
from ..deps import get_client
from ..clients.fityun import FityunClient
from ..schemas import BookRequest, CancelBookingRequest

router = APIRouter(tags=["booking"])

@router.post("/cancel")
def cancel_booking(body: CancelBookingRequest, client: FityunClient = Depends(get_client)):
    return {"info": client.cancel_booking(body.appointid, remarks=body.remarks, branchid=body.branchid)}

@router.post("/book")
def book(body: BookRequest, client: FityunClient = Depends(get_client)):
    return {"info": client.book(scheduleid=body.scheduleid, cardid=body.cardid, ptypeid=body.ptypeid,
        date_num=body.date_num, remarks=body.remarks, branchid=body.branchid,
        course_date=body.course_date or "", price=body.price, ammount=body.ammount,
        original_price=body.original_price)}

@router.get("/appointsuccess")
def appointsuccess(appointid: str = Query(...), branchid: Optional[str] = Query(default=None),
                   client: FityunClient = Depends(get_client)):
    return {"info": client.appointsuccess(appointid, branchid=branchid)}


