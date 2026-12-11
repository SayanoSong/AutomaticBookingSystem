from typing import Optional
from fastapi import APIRouter, Depends, Header
from ..config import settings
from ..deps import get_client
from ..clients.fityun import FityunClient
from ..storage.session_store import store
from ..schemas import LoginRequest

router = APIRouter(tags=["auth"])

@router.post("/login")
def login(body: LoginRequest):
    client = FityunClient()
    try:
        session = client.login(body.mobile, body.pwd, orgid=body.orgid)
    finally:
        client.close()
    token = store.put(session)
    return {"session_token": token, "username": session.username, "branchname": session.branchname,
            "orgid": session.orgid, "branchid": session.branchid, "userid": session.userid}

@router.get("/orgs")
def orgs():
    return {"info": [{"orgid": o.orgid, "name": o.name, "profile": o.profile} for o in settings.org_options]}

@router.get("/branches")
def branches(client: FityunClient = Depends(get_client)):
    return {"info": client.orglist()}

@router.post("/logout")
def logout(x_session_token: str = Header(default="")):
    store.remove(x_session_token)
    return {"status": "ok"}


