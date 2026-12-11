"""Session stores for fityun credentials.

Two interchangeable back-ends expose the same API (put/get/remove/count), so
callers never change:

* InMemorySessionStore  -- process-local dict, resets on restart.
* DatabaseSessionStore  -- SQLAlchemy (SQLite by default, any DB via DATABASE_URL),
  persists across restarts and works across processes.

get() returns a validated Pydantic ``FityunSession`` (or None). `store` is chosen
by SESSION_BACKEND and falls back to memory if the DB cannot be initialised.
"""
import logging
import threading
import uuid

from ..config import settings
from ..clients.fityun import FityunSession

logger = logging.getLogger(__name__)


class InMemorySessionStore:
    def __init__(self):
        self._lock = threading.RLock()
        self._by_token = {}
        self._by_user = {}

    def put(self, session: FityunSession) -> str:
        key = (session.orgid, session.userid)
        token = uuid.uuid4().hex
        with self._lock:
            previous = self._by_user.get(key)
            if previous:
                self._by_token.pop(previous, None)
            self._by_token[token] = session
            self._by_user[key] = token
        return token

    def get_by_user(self, orgid: str, userid: str):
        key = (str(orgid), str(userid))
        with self._lock:
            token = self._by_user.get(key)
            session = self._by_token.get(token) if token else None
            return session.model_copy() if session else None
    def get(self, token: str):
        if not token:
            return None
        with self._lock:
            session = self._by_token.get(token)
            return session.model_copy() if session else None

    def remove(self, token: str) -> bool:
        with self._lock:
            session = self._by_token.pop(token, None)
            if session is not None:
                key = (session.orgid, session.userid)
                if self._by_user.get(key) == token:
                    self._by_user.pop(key, None)
        return session is not None

    def count(self) -> int:
        with self._lock:
            return len(self._by_token)


SessionStore = InMemorySessionStore  # back-compat alias for tests/imports


def _build_cipher():
    key = settings.session_encryption_key
    if not key:
        return None
    try:
        from cryptography.fernet import Fernet
    except Exception:
        logger.warning(
            "SESSION_ENCRYPTION_KEY is set but 'cryptography' is not installed; "
            "tokens will be stored in plaintext."
        )
        return None
    try:
        return Fernet(key.encode() if isinstance(key, str) else key)
    except Exception:
        import base64
        import hashlib
        derived = base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest())
        return Fernet(derived)


class DatabaseSessionStore:
    def __init__(self, url=None):
        from ..storage import database
        from ..models import SessionRecord

        self._url = url or settings.database_url
        self._engine = database.make_engine(self._url)
        self._Session = database.make_sessionmaker(self._engine)
        database.Base.metadata.create_all(bind=self._engine)
        self._Record = SessionRecord
        self._cipher = _build_cipher()

    def _enc(self, value):
        value = value or ""
        if not value or self._cipher is None:
            return value
        return self._cipher.encrypt(value.encode()).decode()

    def _dec(self, value):
        value = value or ""
        if not value or self._cipher is None:
            return value
        try:
            return self._cipher.decrypt(value.encode()).decode()
        except Exception:
            return value

    def put(self, session: FityunSession) -> str:
        token = uuid.uuid4().hex
        with self._Session() as db:
            db.query(self._Record).filter_by(
                orgid=session.orgid, userid=session.userid
            ).delete()
            db.add(
                self._Record(
                    token=token,
                    orgid=session.orgid,
                    userid=session.userid,
                    branchid=session.branchid,
                    username=session.username,
                    branchname=session.branchname,
                    test_token=self._enc(session.test_token),
                    test_sign=self._enc(session.test_sign),
                    mobile=self._enc(session.mobile),
                )
            )
            db.commit()
        return token

    def get(self, token: str):
        if not token:
            return None
        with self._Session() as db:
            rec = db.query(self._Record).filter_by(token=token).first()
            if rec is None:
                return None
            return FityunSession(
                test_token=self._dec(rec.test_token),
                test_sign=self._dec(rec.test_sign),
                userid=rec.userid,
                orgid=rec.orgid,
                branchid=rec.branchid,
                username=rec.username or "",
                branchname=rec.branchname or "",
                mobile=self._dec(rec.mobile),
            )

    def get_by_user(self, orgid: str, userid: str):
        with self._Session() as db:
            rec = db.query(self._Record).filter_by(
                orgid=str(orgid), userid=str(userid)
            ).order_by(self._Record.id.desc()).first()
            if rec is None:
                return None
            return FityunSession(
                test_token=self._dec(rec.test_token),
                test_sign=self._dec(rec.test_sign),
                userid=rec.userid,
                orgid=rec.orgid,
                branchid=rec.branchid,
                username=rec.username or "",
                branchname=rec.branchname or "",
                mobile=self._dec(rec.mobile),
            )
    def remove(self, token: str) -> bool:
        with self._Session() as db:
            deleted = db.query(self._Record).filter_by(token=token).delete()
            db.commit()
        return deleted > 0

    def count(self) -> int:
        with self._Session() as db:
            return db.query(self._Record).count()


def create_store():
    backend = (settings.session_backend or "database").lower()
    if backend == "memory":
        logger.info("Session store: in-memory")
        return InMemorySessionStore()
    try:
        store = DatabaseSessionStore()
        logger.info("Session store: database (%s)", store._url.split("://", 1)[0])
        return store
    except Exception as exc:  # pragma: no cover - defensive
        logger.error("DB session store failed (%s); falling back to memory", exc)
        return InMemorySessionStore()


store = create_store()

