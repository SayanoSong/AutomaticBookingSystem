from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .storage.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SessionRecord(Base):
    """One row per active fityun login session."""

    __tablename__ = "sessions"
    __table_args__ = (UniqueConstraint("orgid", "userid", name="uq_sessions_user"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    token: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    orgid: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    userid: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    branchid: Mapped[str] = mapped_column(String(64), default="0")
    username: Mapped[str] = mapped_column(String(255), default="")
    branchname: Mapped[str] = mapped_column(String(255), default="")
    # Sensitive fields; stored encrypted when SESSION_ENCRYPTION_KEY is set.
    test_token: Mapped[str] = mapped_column(Text, default="")
    test_sign: Mapped[str] = mapped_column(Text, default="")
    mobile: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )


class BookingTaskRecord(Base):
    """A user-scheduled booking attempt

    ``run_at`` is the trigger time chosen by the user (stored as naive UTC);
    ``next_run_at`` is the effective deadline, pushed forward on every retry.
    Ownership is ``(orgid, userid)`` so tasks survive a re-login that rotated the
    session token, and one user never sees another user's tasks.
    """

    __tablename__ = "booking_tasks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    orgid: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    userid: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    branchid: Mapped[str] = mapped_column(String(64), default="0")
    username: Mapped[str] = mapped_column(String(255), default="")

    scheduleid: Mapped[str] = mapped_column(String(64), nullable=False)
    cardid: Mapped[str] = mapped_column(String(64), nullable=False)
    cardname: Mapped[str] = mapped_column(String(255), default="")
    projectname: Mapped[str] = mapped_column(String(255), default="")
    teachername: Mapped[str] = mapped_column(String(255), default="")
    course_date: Mapped[str] = mapped_column(String(32), default="")
    date_num: Mapped[int] = mapped_column(Integer, default=1)
    ammount: Mapped[float] = mapped_column(Float, default=1)
    price: Mapped[str] = mapped_column(String(32), default="")
    remarks: Mapped[str] = mapped_column(String(255), default="")

    run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=8)
    retry_seconds: Mapped[float] = mapped_column(Float, default=1.0)

    appointid: Mapped[str] = mapped_column(String(64), default="")
    last_error: Mapped[str] = mapped_column(Text, default="")
    result_json: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
