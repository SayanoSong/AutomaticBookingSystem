"""Request-scoped tools; identity and booking prices come from the backend."""

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from threading import RLock
from typing import Literal
import re
from urllib.parse import quote, urlencode

from langchain.tools import ToolRuntime, tool

from ..clients.fityun import FityunClient, BookingConflict, FityunRejected
from ..storage.conflict_confirmations import conflict_confirmations
from ..storage.video_cache import video_cache, PreviewNotFound
from ..locales.loader import t
from . import tool_results as results

logger = logging.getLogger(__name__)


class BookingTools:
    def __init__(self, client: FityunClient, user_message: str = "", resources: list | None = None):
        self.client = client
        self.booking_lock = RLock()
        self.attempts: dict[tuple[str, str], dict] = {}
        self.cancellations: dict[tuple[str, str], dict] = {}
        self.user_message = user_message.strip()
        self.resources = resources if resources is not None else []
        self.preview_lock = RLock()

    def _preview(self, scheduleid: str, branchid: str):
        branchid = self._branch(branchid)
        with self.preview_lock:
            try:
                path = video_cache.get(self.client, scheduleid, branchid)
            except PreviewNotFound as exc:
                return {"status": "not_found", "message": str(exc)}
            version = path.stem.rsplit("-", 1)[-1]
            resource = {
                "type": "video", "scheduleid": scheduleid, "branchid": branchid,
                "url": f"/api/course/{quote(scheduleid, safe='')}/preview/cached/{version}?{urlencode({'branchid': branchid})}",
            }
            if resource not in self.resources:
                self.resources.append(resource)
            return {"status": "ready", "message": t("preview.ready"), "resource": resource}

    def _branch(self, branchid: str) -> str:
        branchid = branchid or self.client.session.branchid
        branches = self.client.orglist()["branches"]
        if not any(str(item["branchid"]) == branchid for item in branches):
            raise ValueError("unknown branch")
        return branchid

    def _run(self, operation):
        # Read-only tools may execute concurrently; only submissions need a lock.
        try:
            return operation()
        except Exception as exc:
            logger.warning(t("agent.log_tool_failed", error_type=type(exc).__name__))
            return {"error": t("agent.tool_failed")}

    def _book(self, scheduleid: str, cardid: str, course_date: date, branchid: str, remarks: str):
        with self.booking_lock:
            return self._book_locked(scheduleid, cardid, course_date, branchid, remarks)

    def _cancel(self, appointid: str, branchid: str, remarks: str):
        with self.booking_lock:
            branchid = self._branch(branchid)
            key = (branchid, appointid)
            if key in self.cancellations:
                return self.cancellations[key]
            self.cancellations[key] = {"action": "cancel", "status": "unknown",
                                       "appointid": appointid, "message": t("agent.cancel_unknown")}
            try:
                result = self.client.cancel_booking(appointid, remarks=remarks, branchid=branchid)
            except Exception as exc:
                logger.warning(t("agent.log_cancel_unknown", error_type=type(exc).__name__))
                return self.cancellations[key]
            self.cancellations[key] = {"action": "cancel", **result}
            return self.cancellations[key]

    def _existing_booking(self, scheduleid: str, branchid: str):
        session = self.client.session
        for record in self.client.mycourseslogs(branchid=branchid, status=1):
            if (str(record.get("schedule_id")) == scheduleid
                    and str(record.get("branchid")) == branchid
                    and str(record.get("orgid")) == str(session.orgid)
                    and str(record.get("userid")) == str(session.userid)
                    and str(record.get("appoint_status")) == "1"
                    and record.get("appoint_type") == "appoint"):
                return {"status": "success", "source": "mycourseslogs",
                        "scheduleid": scheduleid, "booking_record_id": record.get("id"),
                        "message": t("agent.already_booked"),
                        "result": results.select(record, results.BOOKED_FIELDS)}
        return None

    def _reconcile(self, key, branchid):
        try:
            existing = self._existing_booking(key[1], branchid)
            if existing:
                self.attempts[key] = existing
        except Exception as exc:
            logger.warning(t("agent.log_booking_unknown", error_type=type(exc).__name__))
        return self.attempts[key]

    def _book_locked(self, scheduleid: str, cardid: str, course_date: date, branchid: str, remarks: str):
        branchid = self._branch(branchid)
        key = (branchid, scheduleid)
        if key in self.attempts:
            return self.attempts[key]
        existing = self._existing_booking(scheduleid, branchid)
        if existing:
            self.attempts[key] = existing
            return existing
        schedules = self.client.dailyschedules(course_date.isoformat(), branchid=branchid)
        schedule = next((item for item in schedules if str(item.get("scheduleid")) == scheduleid), None)
        if schedule and str(schedule.get("schedule_status")) == "6":
            return {"error": t("course_suspended")}
        if not schedule or int(schedule.get("schedule_status", -3)) != 1 or float(schedule.get("left", 0)) <= 0:
            return {"error": t("agent.not_bookable")}
        detail = self.client.scheduleappointinfo(scheduleid, branchid=branchid)
        card = next((item for item in detail.get("user_cards", []) if str(item.get("cardid")) == cardid), None)
        if not card:
            return {"error": t("agent.card_unavailable")}
        try:
            deduct = Decimal(str(card["price"]))
            if not deduct.is_finite() or deduct <= 0:
                raise ValueError("invalid card deduction")
        except (KeyError, InvalidOperation, ValueError):
            return {"error": t("agent.card_unavailable")}
        course = detail.get("course") or {}
        price = str(course.get("price", "")) if int(course.get("is_payfor", 0)) == 1 else None
        # A timeout may occur after submission. Never repeat this course in this run.
        session = self.client.session
        approval_key = (str(session.orgid), str(session.userid), branchid,
                        scheduleid, cardid, course_date.isoformat())
        match = re.fullmatch(re.escape(t("agent.conflict_command")) + r"\s+([a-f0-9]{8})", self.user_message)
        allow_conflict = bool(match and conflict_confirmations.consume(approval_key, match[1]))
        self.attempts[key] = {"status": "unknown", "scheduleid": scheduleid,
                              "message": t("agent.booking_unknown")}
        try:
            result = self.client.book(
                scheduleid=scheduleid, cardid=cardid, branchid=branchid,
                course_date=course_date.isoformat(), date_num=1,
                ammount=float(deduct), price=price, remarks=remarks,
                allow_conflict=allow_conflict,
            )
        except BookingConflict as exc:
            code = conflict_confirmations.issue(approval_key)
            self.attempts[key] = {
                "status": "confirmation_required", "scheduleid": scheduleid,
                "cardid": cardid, "branchid": branchid, "course_date": course_date.isoformat(),
                "conflict": str(exc), "submitted": False,
                "message": t("agent.conflict_confirm", code=code),
            }
            return self.attempts[key]
        except FityunRejected as exc:
            self.attempts[key] = {"status": "rejected", "scheduleid": scheduleid,
                                  "message": str(exc)}
            return self.attempts[key]
        except Exception as exc:
            logger.warning(t("agent.log_booking_unknown", error_type=type(exc).__name__))
            return self._reconcile(key, branchid)
        if not isinstance(result, dict) or not result.get("appointid"):
            return self._reconcile(key, branchid)
        self.attempts[key] = {"status": "success", "scheduleid": scheduleid,
                              "appointid": result["appointid"], "result": results.select(result, results.BOOKING_FIELDS)}
        return self.attempts[key]

@dataclass(frozen=True)
class BookingContext:
    service: BookingTools
    now: str


@tool(description=t("agent.tools.branches"))
def list_branches(runtime: ToolRuntime[BookingContext]) -> dict:
    service = runtime.context.service
    return service._run(lambda: results.branches(service.client.orglist()))


@tool(description=t("agent.tools.month"))
def list_course_dates(startdate: date, runtime: ToolRuntime[BookingContext], branchid: str = "") -> dict:
    service = runtime.context.service
    return service._run(lambda: {"info": results.select(service.client.getmonth(startdate.isoformat(), branchid=service._branch(branchid)), results.DATE_FIELDS)})


@tool(description=t("agent.tools.day"))
def list_courses(course_date: date, runtime: ToolRuntime[BookingContext], branchid: str = "") -> dict:
    service = runtime.context.service
    return service._run(lambda: {"info": results.select(service.client.dailyschedules(course_date.isoformat(), branchid=service._branch(branchid)), results.COURSE_FIELDS)})


@tool(description=t("agent.tools.course"))
def get_course_details(scheduleid: str, runtime: ToolRuntime[BookingContext], branchid: str = "") -> dict:
    service = runtime.context.service
    def load():
        branch = service._branch(branchid)
        detail = results.details(service.client.scheduleappointinfo(scheduleid, branchid=branch))
        course = detail["course"]
        if str(course.get("has_video")) == "1" and course.get("video_url"):
            detail["preview_url"] = f"/api/course/{quote(scheduleid, safe='')}/preview?{urlencode({'branchid': branch})}"
        return detail
    return service._run(load)


@tool(description=t("agent.tools.preview"))
def get_course_preview(scheduleid: str, runtime: ToolRuntime[BookingContext], branchid: str = "") -> dict:
    service = runtime.context.service
    return service._run(lambda: service._preview(scheduleid, branchid))


@tool(description=t("agent.tools.card"))
def get_card_status(cardid: str, runtime: ToolRuntime[BookingContext], branchid: str = "") -> dict:
    service = runtime.context.service
    return service._run(lambda: results.select(service.client.getcardstatus(cardid, branchid=service._branch(branchid)), results.CARD_FIELDS))


@tool(description=t("agent.tools.book"))
def book_course(scheduleid: str, cardid: str, course_date: date, runtime: ToolRuntime[BookingContext], branchid: str = "", remarks: str = "") -> dict:
    service = runtime.context.service
    return service._run(lambda: service._book(scheduleid, cardid, course_date, branchid, remarks))


@tool(description=t("agent.tools.result"))
def get_booking_result(appointid: str, runtime: ToolRuntime[BookingContext], branchid: str = "") -> dict:
    service = runtime.context.service
    return service._run(lambda: results.select(service.client.appointsuccess(appointid, branchid=service._branch(branchid)), results.BOOKING_FIELDS))


@tool(description=t("agent.tools.booked"))
def list_booked_courses(runtime: ToolRuntime[BookingContext], branchid: str = "", status: Literal[1, 0, -1] = 1) -> dict:
    service = runtime.context.service
    return service._run(lambda: {"info": results.select(
        service.client.mycourseslogs(branchid=service._branch(branchid), status=status), results.BOOKED_FIELDS)})


@tool(description=t("agent.tools.cancel"))
def cancel_course(appointid: str, runtime: ToolRuntime[BookingContext], branchid: str = "", remarks: str = "") -> dict:
    service = runtime.context.service
    return service._run(lambda: service._cancel(appointid, branchid, remarks))


BOOKING_TOOLS = (list_branches, list_course_dates, list_courses, get_course_details, get_course_preview,
                 get_card_status, book_course, get_booking_result, list_booked_courses, cancel_course)
