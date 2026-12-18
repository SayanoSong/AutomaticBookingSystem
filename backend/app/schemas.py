from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
class LoginRequest(BaseModel):
    mobile: str = Field(..., min_length=1)
    pwd: str = Field(..., min_length=1)
    orgid: Optional[str] = None
class BookRequest(BaseModel):
    scheduleid: str = Field(..., min_length=1)
    cardid: str = Field(..., min_length=1)
    ptypeid: int = 1
    date_num: int = Field(1, ge=1)
    remarks: str = ""
    branchid: Optional[str] = None
    course_date: Optional[str] = None
    price: Optional[str] = None
    ammount: Optional[float] = Field(None, gt=0)
    original_price: Optional[str] = None
class CancelBookingRequest(BaseModel):
    appointid: str = Field(..., pattern=r"^[0-9]+$")
    remarks: str = Field("", max_length=1000)
    branchid: Optional[str] = None
class TaskCreate(BaseModel):
    scheduleid: str
    cardid: str
    cardname: str = ""
    projectname: str = ""
    teachername: str = ""
    run_at: datetime
    date_num: int = Field(1, ge=1)
    ammount: float = Field(1, gt=0)
    ptypeid: int = 1
    remarks: str = ""
    branchid: Optional[str] = None
    course_date: Optional[str] = None
    price: Optional[str] = None
    original_price: Optional[str] = None
    max_attempts: Optional[int] = Field(None, ge=1)
    retry_seconds: Optional[float] = Field(None, gt=0)
