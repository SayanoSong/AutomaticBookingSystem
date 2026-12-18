"""Select decision-relevant fields without changing upstream booking data."""

BRANCH_FIELDS = {"branchid", "name", "address", "expirydate", "is_expire"}
BOOKED_FIELDS = {
    "id", "orgid", "branchid", "schedule_id", "appoint_status", "appoint_type",
    "status_text", "projectname", "teacherid", "course_time", "time", "roomname",
    "course_starttime", "course_endtime", "wait_position", "date_num", "price",
    "cardid", "is_cancle_limit", "subtitle",
}
DATE_FIELDS = {"date", "week", "is_has_schedule"}
COURSE_FIELDS = {
    "scheduleid", "projectname", "teachername", "teacherid", "roomname",
    "date", "start_hour", "end_hour", "left", "maxstudent", "minstudent",
    "tags", "is_payfor", "price", "schedule_status", "schedule_status_text", "showtype", "tips",
    "date_time_limit", "consume_num",
}
DETAIL_FIELDS = {
    "has_video", "video_url", "has_content", "teach_content", "subtitle", "tags",
    "summary", "difficulty_level", "maxstudent", "keyue_num", "watting_num", "date_str",
    "projectname", "teacher", "teacherid", "projectid", "date", "start_hour",
    "end_hour", "roomname", "is_payfor", "price", "cancle_txt", "is_cancle_limit",
}
CARD_FIELDS = {
    "cardid", "cardname", "price", "unit", "max_appoint_num", "is_need_sign_contract",
    "status", "info", "cardleft", "left", "balance", "expirydate", "is_expire",
    "is_valid", "is_active", "consume_num", "end_date", "start_date",
}
BOOKING_FIELDS = {
    "status", "appoint_status", "appointid", "schedule_id", "cardid", "info",
    "consume_num", "cardleft", "date_str", "course_date", "date_num",
    "projectname", "teachername", "roomname", "start_hour", "end_hour", "wait_position",
}


def select(value, fields):
    if isinstance(value, dict):
        return {key: item for key, item in value.items() if key in fields}
    if isinstance(value, list):
        return [select(item, fields) for item in value]
    return value


def branches(value):
    return {"orgname": value.get("orgname", ""),
            "branches": select(value.get("branches", []), BRANCH_FIELDS)}


def details(value):
    return {"course": select(value.get("course", {}), DETAIL_FIELDS),
            "user_cards": select(value.get("user_cards", []), CARD_FIELDS),
            **({"is_cancle_limit": value["is_cancle_limit"]} if "is_cancle_limit" in value else {})}
