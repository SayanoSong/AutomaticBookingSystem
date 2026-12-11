from fastapi import Header, HTTPException

from .clients.fityun import FityunClient
from .storage.session_store import store
from .locales.loader import t


def get_client(x_session_token: str = Header(default="")):
    session = store.get(x_session_token)
    if session is None:
        raise HTTPException(status_code=401, detail=t("not_logged_in"))
    client = FityunClient(session)
    try:
        yield client
    finally:
        client.close()
