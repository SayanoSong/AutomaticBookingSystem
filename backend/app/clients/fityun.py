import logging
import time
import json
from datetime import datetime
from pathlib import Path
from datetime import date as date_type

from pydantic import BaseModel

import httpx

from ..config import ResolvedOrg, settings
from ..locales.loader import t
from ..agents.tracing import trace_method
from ..storage.branch_cache import branch_cache

logger = logging.getLogger(__name__)


class FityunError(Exception):
    """Raised for application-level or transport-level API failures."""


class BookingConflict(FityunError):
    """Pre-check warning requiring explicit approval before submission."""


class FityunRejected(FityunError):
    """The provider explicitly rejected the request in a valid response."""


class FityunSession(BaseModel):
    test_token: str
    test_sign: str
    userid: str
    orgid: str
    branchid: str
    username: str = ""
    branchname: str = ""
    mobile: str = ""


_SUCCESS_KEYS = (
    "consume_num",
    "cardleft",
    "date_str",
    "projectname",
    "teachername",
    "roomname",
    "course_date",
    "start_hour",
    "end_hour",
    "wait_position",
    "schedule_id",
    "cardid",
    "projectid",
    "orgname",
    "address",
)


def _mmdd(value) -> str:
    """``YYYY-MM-DD`` -> ``MM-DD`` (the format v3 hosts expect for ``date``)."""
    text = str(value or "").strip()
    parts = text.split("-")
    if len(parts) == 3 and len(parts[0]) == 4:
        return parts[1] + "-" + parts[2]
    return text


def _money(value) -> str:
    try:
        return "%.2f" % float(value)
    except (TypeError, ValueError):
        return str(value)


class FityunClient:
    _http_clients = {}

    def __init__(self, session=None):
        self.session = session
        self.org: ResolvedOrg = settings.org_config(session.orgid if session else None)
        verify = settings.httpx_verify
        if verify is False:
            logger.warning("SSL verification is disabled")
        key = (str(verify), settings.request_timeout)
        self._http = self._http_clients.get(key)
        if self._http is None:
            self._http = httpx.Client(timeout=settings.request_timeout, verify=verify, headers={"Accept-Language": "zh-CN,zh;q=0.9", "Accept": "*/*"})
            self._http_clients[key] = self._http

    def close(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _use_org(self, orgid=None) -> ResolvedOrg:
        """Pin the upstream host/appid/API generation for one organization."""
        if orgid and str(orgid) != self.org.orgid:
            self.org = settings.org_config(orgid)
        return self.org

    def _base_headers(self):
        headers = {
            "xweb_xhr": "1",
            "Accept": "*/*",
            "User-Agent": settings.user_agent,
            "Referer": self.org.referer,
        }
        if self.org.language:
            headers["language"] = self.org.language
        return headers

    def _auth_headers(self, content_type, branchid=None):
        s = self.session
        bid = s.branchid if branchid is None or branchid == "" else str(branchid)
        headers = self._base_headers()
        headers.update(
            {
                "sign": s.test_sign,
                "token": s.test_token,
                "userid": s.userid,
                "orgid": s.orgid,
                "branchid": bid,
                "Content-Type": content_type,
            }
        )
        return headers

    def _public_headers(self, content_type, orgid=None, branchid=None):
        """Headers for pre-login endpoints (empty sign/token/userid)."""
        headers = self._base_headers()
        headers.update(
            {
                "sign": "",
                "token": "",
                "userid": "",
                "orgid": str(orgid or settings.default_orgid),
                "branchid": str(
                    branchid
                    if branchid not in (None, "")
                    else settings.default_branchid
                ),
                "Content-Type": content_type,
            }
        )
        return headers

    @staticmethod
    def _validate(response):
        if response.status_code >= 400:
            raise FityunError(t("upstream_http", status=response.status_code))
        try:
            payload = response.json()
        except Exception as exc:
            raise FityunError(t("upstream_json")) from exc
        if payload.get("status") != 0:
            msg = payload.get("msg") or payload.get("info") or "閻犲洭鏀遍惇鐗堝緞鏉堫偉袝"
            if isinstance(msg, (dict, list)):
                msg = "閻犲洭鏀遍惇鐗堝緞鏉堫偉袝"
            raise FityunRejected(str(msg))
        return payload

    def _request(self, method, path, *, params=None, data=None, headers=None):
        url = self.org.base + path
        try:
            response = self._http.request(method, url, params=params, data=data, headers=headers)
        except httpx.RequestError as exc:
            raise FityunError("无法连接第三方服务器: " + str(exc)) from exc
        try:
            result = response.json()
        except Exception:
            result = response.text
        self._write_request_log(method, url, params, data, headers, result)
        return self._validate(response)

    @staticmethod
    def _write_request_log(method, url, params, data, headers, result):
        log_dir = Path(__file__).resolve().parents[1] / "log"
        log_dir.mkdir(parents=True, exist_ok=True)
        record = {"time": datetime.now().isoformat(timespec="seconds"), "method": method, "url": url, "headers": headers or {}, "payload": params if params is not None else data, "result": result}
        with (log_dir / (datetime.now().strftime("%Y-%m-%d") + ".log")).open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    def login(self, mobile, pwd, orgid=None):
        org = self._use_org(orgid)
        headers = self._base_headers()
        headers.update(
            {
                "sign": "",
                "token": "",
                "userid": "",
                "branchid": settings.default_branchid,
                "orgid": str(orgid or settings.default_orgid),
                "Content-Type": "application/x-www-form-urlencoded",
                "referrer-policy": "origin",
            }
        )
        payload = self._request(
            "POST",
            "/account/newlogin",
            data={"mobile": mobile, "pwd": pwd, "openid": ""},
            headers=headers,
        )
        info = payload.get("info") or {}
        if not info.get("test_token") or not info.get("test_sign"):
            raise FityunError(t("login_missing_tokens"))
        self.session = FityunSession(
            test_token=info["test_token"],
            test_sign=info["test_sign"],
            userid=str(info.get("userid", "")),
            orgid=str(info.get("orgid") or orgid or settings.default_orgid),
            branchid=str(info.get("branchid", settings.default_branchid)),
            username=info.get("username", ""),
            branchname=info.get("branchname", ""),
            mobile=mobile,
        )
        self._use_org(self.session.orgid)
        if org.orgid != self.org.orgid:
            logger.info("resolved upstream org=%s", self.org.orgid)
        return self.session

    @trace_method
    def orglist(self, orgid=None):
        oid = str(orgid or (self.session.orgid if self.session else settings.default_orgid))
        self._use_org(oid)
        key = self.org.model_dump_json()
        return branch_cache.get(key, lambda: self._load_orglist(oid))

    def _load_orglist(self, orgid=None):
        """List all branches for an org. Works without login (public headers).

        Legacy hosts answer ``info = {orgname, org_info: [...]}``; v3 hosts answer
        ``info = [...]`` directly. Both are normalized to the same branch shape.
        """
        oid = str(
            orgid or (self.session.orgid if self.session else settings.default_orgid)
        )
        self._use_org(oid)
        payload = self._request(
            "GET",
            "/org/orglist",
            headers=self._public_headers("application/json", orgid=oid),
        )
        info = payload.get("info")
        if isinstance(info, dict):
            raw = info.get("org_info") or []
            orgname = info.get("orgname", "")
        else:
            raw = info or []
            orgname = ""
        branches = []
        for b in raw:
            branches.append(
                {
                    "branchid": str(b.get("id", "")),
                    "name": b.get("branch_name", ""),
                    "address": b.get("address", ""),
                    "telphone": b.get("telphone") or b.get("mobile", ""),
                    "photo": b.get("photo_name_url", ""),
                    "expirydate": b.get("expirydate", ""),
                    "is_expire": b.get("is_expire", ""),
                }
            )
        if not orgname and branches:
            orgname = self.org.name
        return {"orgname": orgname, "branches": branches}

    @trace_method
    def getmonth(self, startdate, schedule_type=1, branchid=None):
        if self.org.is_v3:
            payload = self._request(
                "GET",
                "/tuancourse/getscheduledatebyshowdays",
                params={"schedule_type": schedule_type},
                headers=self._auth_headers("application/json", branchid),
            )
            info = payload.get("info", {})
            if not isinstance(info, dict):
                return []
            # v3 returns {"YYYY-MM-DD": number}; expose the same shape used
            # by the legacy calendar endpoint.
            result = []
            for day, count in info.items():
                try:
                    week = date_type.fromisoformat(str(day)).isoweekday()
                except ValueError:
                    week = ""
                result.append(
                    {
                        "date": str(day),
                        "week": week,
                        "is_has_schedule": 1 if int(count or 0) > 0 else 0,
                    }
                )
            return result
        payload = self._request(
            "GET",
            "/tuancourse/getmonth",
            params={"startdate": startdate, "schedule_type": schedule_type},
            headers=self._auth_headers("application/json", branchid),
        )
        return payload["info"]

    @trace_method
    def dailyschedules(
        self,
        date,
        is_appoint=0,
        tagname="",
        teacherid=-1,
        classroomid=-1,
        branchid=None,
    ):
        payload = self._request(
            "GET",
            "/tuancourse/dailyschedules",
            params={
                "date": date,
                "is_appoint": is_appoint,
                "tagname": tagname,
                "teacherid": teacherid,
                "classroomid": classroomid,
            },
            headers=self._auth_headers("application/json", branchid),
        )
        # The legacy profile returns ``info`` as the schedule list, while v3
        # wraps the same list in ``info.list`` together with filter metadata.
        # Keep the API response stable for callers of /api/day.
        info = payload.get("info", [])
        if isinstance(info, dict):
            info = info.get("list", [])
        if not isinstance(info, list):
            return []
        return [
            {**course, "schedule_status_text": t("course_suspended")}
            if isinstance(course, dict) and str(course.get("schedule_status")) == "6"
            else course
            for course in info
        ]

    @trace_method
    def scheduleappointinfo(self, scheduleid, branchid=None):
        params = {"scheduleid": scheduleid}
        if self.org.is_v3:
            params.update(type=1, schedule_status=1)
        payload = self._request(
            "GET",
            "/tuancourse/scheduleappointinfo",
            params=params,
            headers=self._auth_headers("application/json", branchid),
        )
        return payload["info"]

    @trace_method
    def getcardstatus(self, cardid, branchid=None):
        payload = self._request(
            "GET",
            "/card/getcardstatus",
            params={"cardid": cardid},
            headers=self._auth_headers("application/json", branchid),
        )
        return payload["info"]

    @trace_method
    def mycourseslogs(self, branchid=None, *, status=1):
        """Normalize legacy 164_Full.txt and paginated v3 1429_Full.txt."""
        if type(status) is not int or status not in (1, 0, -1):
            raise ValueError(t("agent.booking_status_invalid"))
        paginated = self.org.is_v3
        page_size = 6 if paginated else 1000
        records = []
        seen = set()
        for page in range(1, 101):
            payload = self._request(
                "GET", "/uc/mycourseslogs",
                params={"status": status, "is_page": int(paginated), "page": page, "pagesize": page_size},
                headers=self._auth_headers("application/json", branchid),
            )
            info = payload.get("info")
            if not isinstance(info, list) or not all(isinstance(row, dict) for row in info):
                raise FityunError(t("agent.booking_list_invalid"))
            if paginated:
                # A repeated page can indicate that the upstream ignored `page`.
                fingerprint = json.dumps(info, sort_keys=True, ensure_ascii=True)
                if info and fingerprint in seen:
                    raise FityunError(t("agent.booking_pagination_failed"))
                seen.add(fingerprint)
            records.extend(info)
            if not paginated or len(info) < page_size:
                return records
        # Do not mistake an incomplete directory for absence of a booking.
        raise FityunError(t("agent.booking_pagination_failed"))

    @trace_method
    def cancel_booking(self, appointid, remarks="", branchid=None):
        """Check record ownership before sending the captured cancellation body."""
        if self.session is None:
            raise FityunError(t("not_logged_in"))
        appointid = str(appointid).strip()
        if not appointid.isdigit():
            raise FityunError(t("agent.cancel_not_found"))
        bid = str(self.session.branchid if branchid in (None, "") else branchid)
        for status in (1, 0, -1):
            for record in self.mycourseslogs(branchid=bid, status=status):
                if (str(record.get("id")) == appointid
                        and str(record.get("orgid")) == str(self.session.orgid)
                        and str(record.get("userid")) == str(self.session.userid)
                        and str(record.get("branchid")) == bid
                        and record.get("appoint_type") == "appoint"
                        and str(record.get("schedule_type")) == "1"
                        and str(record.get("appoint_status")) == str(status)):
                    if status == -1:
                        return {"status": "cancelled", "appointid": appointid,
                                "submitted": False, "message": t("agent.already_cancelled")}
                    payload = self._cancel_appoint(appointid, remarks, bid)
                    return {"status": "cancelled", "appointid": appointid,
                            "submitted": True, "message": payload.get("info") or t("agent.cancel_success")}
        raise FityunError(t("agent.cancel_not_found"))

    @trace_method
    def _cancel_appoint(self, appointid, remarks, branchid):
        """450_Full.txt (legacy), 1484_Full.txt (v3); no automatic retry."""
        body = {"appointid": appointid, "remarks": remarks}
        if self.org.is_v3:
            body.update({"ischeck": 0, "userid": self.session.userid})
        return self._request(
            "POST", "/tuancourse/cancleappoint", data=body,
            headers=self._auth_headers("application/x-www-form-urlencoded", branchid),
        )

    @trace_method
    def appointcheck(
        self, scheduleid, cardid, ptypeid=1, time_="", projectid="", branchid=None
    ):
        payload = self._request(
            "GET",
            "/tuancourse/appointcheck",
            params={
                "scheduleid": scheduleid,
                "ptypeid": ptypeid,
                "cardid": cardid,
                "time": time_,
                "projectid": projectid,
            },
            headers=self._auth_headers("application/json", branchid),
        )
        return payload["info"]

    @trace_method
    def appoint(
        self,
        scheduleid,
        cardid,
        date_num=1,
        ammount=1,
        date_type=1,
        is_online=0,
        price="0.00",
        seat="",
        seat_num="",
        remarks="",
        course_date="",
        original_price=None,
        branchid=None,
    ):
        """Submit a booking.

        The v3 hosts send a wider body (``payMethod`` / ``date`` / ``couponid`` /
        package + reward fields) and quote amounts with two decimals; legacy hosts
        keep the exact body proven by the DOUBLE capture.
        """
        body = {
            "scheduleid": scheduleid,
            "cardid": cardid,
            "date_num": date_num,
            "ammount": ammount,
            "date_type": date_type,
            "is_online": is_online,
            "price": price,
            "seat": seat,
            "seat_num": seat_num,
            "remarks": remarks,
        }
        if self.org.is_v3:
            body.update(
                {
                    "price": _money(price),
                    "ammount": _money(ammount),
                    "original_price": _money(
                        original_price if original_price is not None else price
                    ),
                    "seat_num": seat_num or 0,
                    "package_id": "",
                    "customer_package_id": "",
                    "couponid": "",
                    "payMethod": "card",
                    "date": _mmdd(course_date),
                    "rewards_record_id": 0,
                    "appoint_family_str": "",
                }
            )
        payload = self._request(
            "POST",
            "/tuancourse/appoint",
            data=body,
            headers=self._auth_headers("application/x-www-form-urlencoded", branchid),
        )
        return payload

    @trace_method
    def appointsuccess(self, appointid, branchid=None):
        """Query the outcome of a booking that answered synchronously (v3 hosts).

        v3 hosts leave ``guid`` empty and put the appointid straight into ``info``,
        so ``/tuancourse/getinfobyguid`` polling does not apply; ``appointid`` is
        checked here instead. The reply shape is not captured yet, so the payload is
        returned untouched and merged defensively by :meth:`book`.
        """
        payload = self._request(
            "GET",
            "/tuancourse/appointsuccess",
            params={"appointid": appointid},
            headers=self._auth_headers("application/json", branchid),
        )
        return payload.get("info")

    @trace_method
    def getinfobyguid(self, guid, branchid=None):
        payload = self._request(
            "GET",
            "/tuancourse/getinfobyguid",
            params={"guid": guid},
            headers=self._auth_headers("application/json", branchid),
        )
        return payload["info"]

    @staticmethod
    def _sync_result(payload, date_num):
        """Turn a synchronous ``appoint`` reply into the standard result dict."""
        info = payload.get("info")
        if isinstance(info, dict):
            appointid = info.get("appointid")
        else:
            appointid = info
        text = str(appointid or "").strip()
        if not text.isdigit():
            return None
        return {
            "status": 0,
            "appointid": int(text),
            "consumeid": 0,
            "info": "预约状态查询完成",
            "date_num": date_num,
        }

    @staticmethod
    def _merge_status(info, base):
        """Fold an ``appointsuccess`` reply into the standard result dict.

        Verified reply (capture ``2587_Full.txt``) is the appointment record itself:
        ``status`` / ``consume_num`` / ``cardleft`` / ``date_str`` / ``projectname`` /
        ``teachername`` / ``roomname`` / ``schedule_id`` / ``wait_position`` ... It does
        **not** echo ``appointid``, so the id we queried with is kept, and its ``status``
        is the booking record's state (1) rather than our transport status -> it is
        published as ``appoint_status`` so ``status`` keeps its transport meaning
        (``0`` means the upstream request succeeded).
        """
        merged = dict(base)
        if isinstance(info, dict):
            for key in _SUCCESS_KEYS:
                if info.get(key) not in (None, ""):
                    merged[key] = info[key]
            for key in ("appointid", "consumeid", "date_num"):
                if info.get(key):
                    merged[key] = info[key]
            text = info.get("info")
            if isinstance(text, str) and text.strip():
                merged["info"] = text.strip()
            if "status" in info:
                merged["appoint_status"] = info.get("status")
            merged["raw"] = info
        elif isinstance(info, str) and info.strip():
            merged["info"] = info.strip()
        return merged

    @trace_method
    def book(
        self,
        scheduleid,
        cardid,
        ptypeid=1,
        date_num=1,
        remarks="",
        poll_timeout_s=8.0,
        poll_interval_s=0.8,
        branchid=None,
        course_date="",
        price=None,
        ammount=None,
        original_price=None,
        confirm=True,
        allow_conflict=False,
    ):
        """Pre-check, submit the booking, then resolve the reply (sync or async).

        ``ammount`` is the number of lessons/times the card is charged for and comes
        from ``user_cards[].price`` of the selected card; ``price``/``original_price``
        fall back to it on v3 hosts and to ``0.00`` on legacy hosts.
        """
        if self.session is None:
            raise FityunError(t("booking_failed"))

        deduct = date_num if ammount is None else ammount
        if price in (None, ""):
            price = deduct if self.org.is_v3 else "0.00"

        check = self.appointcheck(
            scheduleid=scheduleid, cardid=cardid, ptypeid=ptypeid, branchid=branchid
        )
        if isinstance(check, dict) and check.get("status") not in (0, None):
            message = str(check.get("info") or t("booking_check_failed"))
            is_conflict = check.get("status") == 1 and (
                "相同时间" in message or "冲突" in message
            )
            if is_conflict and not allow_conflict:
                raise BookingConflict(message)
            if not is_conflict:
                raise FityunRejected(message)

        payload = self.appoint(
            scheduleid=scheduleid,
            cardid=cardid,
            date_num=date_num,
            ammount=deduct,
            price=price,
            original_price=original_price,
            remarks=remarks,
            course_date=course_date,
            branchid=branchid,
        )
        guid = payload.get("guid")

        # v3 hosts answer synchronously: empty ``guid`` plus ``info`` = the appointid.
        # That already means the seat is taken, so a failed status lookup must never
        # turn a successful booking into an error (a retry would double-book).
        if not guid:
            done = self._sync_result(payload, date_num)
            if done is None:
                raise FityunError(t("booking_missing_guid"))
            if not confirm:
                return done
            try:
                status = self.appointsuccess(done["appointid"], branchid=branchid)
            except FityunError as exc:
                logger.warning("预约结果查询失败，预约本身可能已经成功: %s", exc)
                done["info"] = t("booking_success")
                return done
            return self._merge_status(status, done)

        deadline = time.time() + poll_timeout_s
        last = None
        while True:
            info = self.getinfobyguid(guid, branchid=branchid)
            last = info
            if isinstance(info, dict) and info:
                status = info.get("status")
                if info.get("appointid"):
                    return info
                if status not in (0, None):
                    raise FityunError(str(info.get("info") or t("booking_failed")))
            if time.time() >= deadline:
                break
            time.sleep(poll_interval_s)

        if isinstance(last, dict) and last.get("info"):
            raise FityunError(str(last.get("info")))
        raise FityunError(t("booking_timeout"))



