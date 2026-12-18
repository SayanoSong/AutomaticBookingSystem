"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  App,
  Avatar,
  Button,
  Card,
  DatePicker,
  Empty,
  Flex,
  Form,
  Input,
  List,
  Radio,
  Select,
  Space,
  Spin,
  Switch,
  Tag,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import AIChat from "@/components/AIChat";
import { t } from "@/locales/zh-CN";
import {
  api,
  getToken,
  setToken,
  isBookable,
  statusMeta,
  parseDateTimeLimit,
  type BookingTask,
  type Branch,
  type Course,
  type CourseDetail,
  type LoginResponse,
  type MonthDay,
  type OrgOption,
} from "@/lib/api";

const USER_KEY = "abs_user";

const TASK_STATUS: Record<string, { label: string; color: string }> = {
  pending: { label: t("page.taskStatus.pending"), color: "blue" },
  running: { label: t("page.taskStatus.running"), color: "processing" },
  success: { label: t("page.taskStatus.success"), color: "green" },
  failed: { label: t("page.taskStatus.failed"), color: "red" },
  cancelled: { label: t("page.taskStatus.cancelled"), color: "default" },
};

function weekLabel(w: string | number): string {
  const day = String(w);
  return t(["1", "2", "3", "4", "5", "6", "7"].includes(day)
    ? `page.week.${day}` : "page.week.unknown", { day });
}

function tagColor(tone: string): string {
  return tone === "ok"
    ? "green"
    : tone === "bad"
      ? "red"
      : tone === "warn"
        ? "orange"
        : "default";
}

function readStoredUser(): LoginResponse | null {
  if (typeof window === "undefined" || !getToken()) return null;
  try {
    return JSON.parse(
      localStorage.getItem(USER_KEY) || "null",
    ) as LoginResponse | null;
  } catch {
    return null;
  }
}

export default function Page() {
  const { message } = App.useApp();
  const [form] = Form.useForm<{ mobile: string; pwd: string }>();

  const [user, setUser] = useState<LoginResponse | null>(null);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [bookResult, setBookResult] = useState("");
  const [tasks, setTasks] = useState<BookingTask[]>([]);
  const [tasksLoading, setTasksLoading] = useState(false);
  const [scheduleTime, setScheduleTime] = useState<Dayjs | null>(null);
  const [orgs, setOrgs] = useState<OrgOption[]>([]);
  const [selectedOrg, setSelectedOrg] = useState("");

  const [branches, setBranches] = useState<Branch[]>([]);
  const [orgName, setOrgName] = useState("");
  const [selectedBranch, setSelectedBranch] = useState("");

  const [selectedDate, setSelectedDate] = useState("");
  const [monthDays, setMonthDays] = useState<MonthDay[]>([]);
  const [courses, setCourses] = useState<Course[]>([]);
  const [coursesLoading, setCoursesLoading] = useState(false);

  const [onlyBookable, setOnlyBookable] = useState(true);
  const [tagFilter, setTagFilter] = useState<string | undefined>();
  const [teacherFilter, setTeacherFilter] = useState<number | undefined>();
  const [roomFilter, setRoomFilter] = useState<string | undefined>();

  const [detail, setDetail] = useState<CourseDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [selectedSchedule, setSelectedSchedule] = useState<number | null>(null);
  const [selectedCard, setSelectedCard] = useState("");
  const [remarks, setRemarks] = useState("");

  const branchId = selectedBranch || undefined;

  useEffect(() => {
    const u = readStoredUser();
    setUser(u);
    setSelectedDate(dayjs().format("YYYY-MM-DD"));
    if (u) setSelectedBranch(u.branchid || "");
    setReady(true);
  }, []);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const d = await api.orgs();
        if (!alive) return;
        const list = d.info || [];
        setOrgs(list);
        setSelectedOrg((prev) => prev || list[0]?.orgid || "");
      } catch {
        /* org list load failure is non-fatal; login falls back to default org */
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  const resetCourseView = useCallback(() => {
    setDetail(null);
    setSelectedSchedule(null);
    setSelectedCard("");
    setRemarks("");
  }, []);

  const loadMonth = useCallback(
    async (date: string, bid?: string) => {
      try {
        const data = await api.month(date, bid);
        setMonthDays(
          (data.info || []).filter((x) => Number(x.is_has_schedule) === 1),
        );
      } catch (e) {
        message.error(t("page.loadMonthFailed", { error: (e as Error).message }));
      }
    },
    [message],
  );

  const loadDay = useCallback(
    async (date: string, bid?: string) => {
      setCoursesLoading(true);
      setError("");
      resetCourseView();
      try {
        const data = await api.day(date, bid);
        setCourses(data.info || []);
      } catch (e) {
        setCourses([]);
        setError(t("page.loadDayFailed", { error: (e as Error).message }));
      } finally {
        setCoursesLoading(false);
      }
    },
    [resetCourseView],
  );

  useEffect(() => {
    if (!user) return;
    let alive = true;
    (async () => {
      try {
        const d = await api.branches();
        if (!alive) return;
        const list = d.info?.branches || [];
        setBranches(list);
        setOrgName(d.info?.orgname || "");
        setSelectedBranch(
          (prev) => prev || user.branchid || (list[0]?.branchid ?? ""),
        );
      } catch (e) {
        if (alive) message.error(t("page.loadBranchesFailed", { error: (e as Error).message }));
      }
    })();
    return () => {
      alive = false;
    };
  }, [user, message]);

  useEffect(() => {
    if (!user || !selectedDate) return;
    setBookResult("");
    loadMonth(selectedDate, branchId);
    loadDay(selectedDate, branchId);
  }, [user, selectedDate, selectedBranch, loadMonth, loadDay, branchId]);

  const teacherOptions = useMemo(() => {
    const map = new Map<number, string>();
    courses.forEach((c) => {
      if (c.teacherid != null) map.set(Number(c.teacherid), c.teachername);
    });
    return Array.from(map, ([value, label]) => ({ value, label }));
  }, [courses]);

  const roomOptions = useMemo(
    () =>
      Array.from(new Set(courses.map((c) => c.roomname).filter(Boolean))).map(
        (r) => ({ value: r, label: r }),
      ),
    [courses],
  );

  const tagOptions = useMemo(() => {
    const set = new Set<string>();
    courses.forEach((c) => (c.tags || []).forEach((t) => set.add(t)));
    return Array.from(set, (t) => ({ value: t, label: t }));
  }, [courses]);

  const filteredCourses = useMemo(
    () =>
      courses.filter((c) => {
        if (onlyBookable && !isBookable(c)) return false;
        if (tagFilter && !(c.tags || []).includes(tagFilter)) return false;
        if (teacherFilter != null && Number(c.teacherid) !== teacherFilter)
          return false;
        if (roomFilter && c.roomname !== roomFilter) return false;
        return true;
      }),
    [courses, onlyBookable, tagFilter, teacherFilter, roomFilter],
  );

  async function onLogin(values: { mobile: string; pwd: string }) {
    setBusy(true);
    setError("");
    try {
      const res = await api.login(
        values.mobile.trim(),
        values.pwd,
        selectedOrg || undefined,
      );
      setToken(res.session_token);
      localStorage.setItem(USER_KEY, JSON.stringify(res));
      setUser(res);
      setSelectedBranch(res.branchid || "");
      form.resetFields();
      message.success(t("page.loggedIn", { user: res.username || values.mobile }));
    } catch (err) {
      setError(t("page.loginFailed", { error: (err as Error).message }));
    } finally {
      setBusy(false);
    }
  }

  async function onLogout() {
    try {
      await api.logout();
    } catch {
      /* ignore */
    }
    setToken("");
    localStorage.removeItem(USER_KEY);
    setUser(null);
    setCourses([]);
    setMonthDays([]);
    setBranches([]);
    setSelectedBranch("");
    resetCourseView();
    setBookResult("");
    message.info(t("page.loggedOut"));
  }

  async function onSelectCourse(scheduleid: number) {
    if (selectedSchedule === scheduleid) {
      resetCourseView();
      return;
    }
    setSelectedSchedule(scheduleid);
    setSelectedCard("");
    setDetailLoading(true);
    setError("");
    try {
      const data = await api.course(scheduleid, branchId);
      setDetail(data.info || null);
      const list = data.info?.user_cards || [];
      if (list.length === 1) setSelectedCard(String(list[0].cardid));
    } catch (e) {
      setError(t("page.loadDetailFailed", { error: (e as Error).message }));
      resetCourseView();
    } finally {
      setDetailLoading(false);
    }
  }

  async function onBook() {
    if (selectedSchedule === null || !selectedCard) return;
    setBusy(true);
    setError("");
    try {
      const deduct = Number(selectedCardObj?.price) || 1;
      const res = await api.book({
        scheduleid: String(selectedSchedule),
        cardid: selectedCard,
        ptypeid: 1,
        date_num: 1,
        remarks,
        branchid: branchId,
        ammount: deduct,
        course_date: courseInfo?.date || selectedDate,
        price:
          Number(courseInfo?.is_payfor) === 1
            ? String(courseInfo?.price ?? "")
            : undefined,
      });
      const d = res.info;
      const bits = [
        d?.date_str,
        d?.consume_num ? t("page.deduction", { amount: d.consume_num }) : "",
        d?.cardleft ? t("page.balance", { amount: d.cardleft }) : "",
      ].filter(Boolean);
      const extra = bits.length
        ? bits.join(t("page.separator"))
        : d?.info && d.info !== t("page.bookingSuccess") ? d.info : "";
      setBookResult(t("page.bookingResult", {
        id: d?.appointid ?? "-",
        extra: extra ? t("page.parenthesized", { text: extra }) : "",
      }));
      message.success(t("page.bookingSuccess"));
      resetCourseView();
      loadDay(selectedDate, branchId);
    } catch (e) {
      setError(t("page.bookingFailed", { error: (e as Error).message }));
    } finally {
      setBusy(false);
    }
  }

  const loadTasks = useCallback(async () => {
    if (!getToken()) return;
    setTasksLoading(true);
    try {
      const data = await api.tasks();
      setTasks(data.info || []);
    } catch {
      /* Task list failures do not interrupt the main flow. */
    } finally {
      setTasksLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!user) {
      setTasks([]);
      return;
    }
    loadTasks();
  }, [user, loadTasks]);

  useEffect(() => {
    const live = tasks.some(
      (x) => x.status === "pending" || x.status === "running",
    );
    if (!live) return;
    const timer = setInterval(loadTasks, 4000);
    return () => clearInterval(timer);
  }, [tasks, loadTasks]);

  async function onSchedule() {
    if (selectedSchedule === null || !selectedCard || !scheduleTime) return;
    setBusy(true);
    setError("");
    try {
      await api.createTask({
        scheduleid: String(selectedSchedule),
        cardid: selectedCard,
        run_at: scheduleTime.toISOString(),
        branchid: branchId,
        date_num: 1,
        ammount: cardDeduct,
        course_date: courseInfo?.date || selectedDate,
        price:
          Number(courseInfo?.is_payfor) === 1
            ? String(courseInfo?.price ?? "")
            : undefined,
        cardname: selectedCardObj?.cardname,
        projectname: courseInfo?.projectname,
        teachername: courseInfo?.teacher,
        remarks,
      });
      message.success(
        t("page.scheduled", { time: scheduleTime.format("MM-DD HH:mm:ss") }),
      );
      setScheduleTime(null);
      loadTasks();
    } catch (e) {
      setError(t("page.scheduleFailed", { error: (e as Error).message }));
    } finally {
      setBusy(false);
    }
  }

  async function onCancelTask(id: number) {
    try {
      await api.cancelTask(id);
      message.success(t("page.taskCancelled", { id }));
      loadTasks();
    } catch (e) {
      setError(t("page.cancelTaskFailed", { error: (e as Error).message }));
    }
  }
  if (!ready) {
    return (
      <div className="wrap">
        <Flex justify="center" style={{ padding: 80 }}>
          <Spin size="large" />
        </Flex>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="wrap">
        <div className="app-header">
          <div className="app-title">{t("page.appTitle")}</div>
        </div>
        <Card className="login-card" title={t("page.login")}>
          {error && (
            <Alert
              type="error"
              showIcon
              message={error}
              style={{ marginBottom: 16 }}
            />
          )}
          <Form form={form} layout="vertical" onFinish={onLogin}>
            <Form.Item label={t("page.organization")}>
              <Select
                placeholder={t("page.selectOrganization")}
                value={selectedOrg || undefined}
                onChange={(v) => setSelectedOrg(String(v))}
                options={orgs.map((o) => ({ value: o.orgid, label: o.name }))}
              />
            </Form.Item>
            <Form.Item
              name="mobile"
              label={t("page.account")}
              rules={[{ required: true, message: t("page.enterMobile") }]}
            >
              <Input
                placeholder={t("page.enterMobile")}
                autoComplete="username"
                size="large"
              />
            </Form.Item>
            <Form.Item
              name="pwd"
              label={t("page.password")}
              rules={[{ required: true, message: t("page.enterPassword") }]}
            >
              <Input.Password
                placeholder={t("page.enterPassword")}
                autoComplete="current-password"
                size="large"
              />
            </Form.Item>
            <Button
              type="primary"
              htmlType="submit"
              loading={busy}
              block
              size="large"
            >{t("page.login")}</Button>
          </Form>
          <div className="muted" style={{ marginTop: 12 }}>{t("page.loginPrivacy")}</div>
        </Card>
      </div>
    );
  }

  const cards = detail?.user_cards || [];
  const courseInfo = detail?.course;
  const selectedCardObj = cards.find(
    (cd) => String(cd.cardid) === selectedCard,
  );
  const cardDeduct = Number(selectedCardObj?.price) || 1;
  const currentBranch = branches.find((b) => b.branchid === selectedBranch);

  return (
    <div className="wrap">
      <Flex className="app-header" justify="space-between" align="center">
        <div className="app-title">{t("page.appTitle")}</div>
        <Space>
          <span className="muted">
            {user.branchname ? user.branchname + t("page.separator") : ""}
            {user.username}
          </span>
          <Button size="small" onClick={onLogout}>{t("page.logout")}</Button>
        </Space>
      </Flex>

      {bookResult && (
        <Alert
          className="section"
          type="success"
          showIcon
          closable
          message={bookResult}
          onClose={() => setBookResult("")}
        />
      )}
      {error && (
        <Alert
          className="section"
          type="error"
          showIcon
          closable
          message={error}
          onClose={() => setError("")}
        />
      )}

      {branches.length > 0 && (
        <Card
          className="section"
          size="small"
          title={t("page.branchStep")}
          extra={orgName ? <span className="muted">{orgName}</span> : null}
        >
          <Select
            style={{ width: "100%" }}
            placeholder={t("page.selectBranch")}
            value={selectedBranch || undefined}
            onChange={(v) => setSelectedBranch(String(v))}
            options={branches.map((b) => ({
              value: b.branchid,
              label:
                b.branchid === user.branchid ? t("page.defaultBranch", { name: b.name }) : b.name,
            }))}
          />
          {currentBranch && (
            <div className="muted" style={{ marginTop: 8 }}>
              {currentBranch.address}
              {currentBranch.telphone ? t("page.separator") + currentBranch.telphone : ""}
            </div>
          )}
        </Card>
      )}

      <Card className="section" size="small" title={t("page.dateStep")}>
        <Space wrap>
          <DatePicker
            allowClear={false}
            value={selectedDate ? dayjs(selectedDate) : null}
            onChange={(d: Dayjs | null) =>
              d && setSelectedDate(d.format("YYYY-MM-DD"))
            }
          />
          <Button
            loading={coursesLoading}
            onClick={() => {
              loadMonth(selectedDate, branchId);
              loadDay(selectedDate, branchId);
            }}
          >{t("page.refresh")}</Button>
        </Space>
        <div style={{ marginTop: 12 }}>
          <div className="muted" style={{ marginBottom: 8 }}>{t("page.recentDates")}</div>
          <Space wrap size={[6, 6]}>
            {monthDays.slice(0, 42).map((d) => (
              <Tag.CheckableTag
                key={d.date}
                checked={d.date === selectedDate}
                onChange={() => setSelectedDate(d.date)}
              >
                {d.date.slice(5)} {weekLabel(d.week)}
              </Tag.CheckableTag>
            ))}
            {!monthDays.length && <span className="muted">{t("page.noData")}</span>}
          </Space>
        </div>
      </Card>

      <Card
        className="section"
        size="small"
        title={t("page.courseStep", { date: selectedDate })}
      >
        <div className="filters">
          <Space wrap size={[12, 8]}>
            <Space size={6}>
              <Switch
                size="small"
                checked={onlyBookable}
                onChange={setOnlyBookable}
              />
              <span>{t("page.onlyBookable")}</span>
            </Space>
            <Select
              allowClear
              placeholder={t("page.tag")}
              style={{ width: 140 }}
              value={tagFilter}
              options={tagOptions}
              onChange={(v) => setTagFilter(v as string | undefined)}
            />
            <Select
              allowClear
              placeholder={t("page.teacher")}
              style={{ width: 140 }}
              value={teacherFilter}
              options={teacherOptions}
              onChange={(v) => setTeacherFilter(v as number | undefined)}
            />
            <Select
              allowClear
              placeholder={t("page.room")}
              style={{ width: 140 }}
              value={roomFilter}
              options={roomOptions}
              onChange={(v) => setRoomFilter(v as string | undefined)}
            />
            <Button
              size="small"
              onClick={() => {
                setOnlyBookable(false);
                setTagFilter(undefined);
                setTeacherFilter(undefined);
                setRoomFilter(undefined);
              }}
            >{t("page.reset")}</Button>
          </Space>
        </div>
        <List
          loading={coursesLoading}
          dataSource={filteredCourses}
          locale={{
            emptyText: (
              <Empty
                description={
                  courses.length ? t("page.noMatchingCourses") : t("page.noCourses")
                }
              />
            ),
          }}
          renderItem={(c) => {
            const meta = statusMeta(c.schedule_status);
            const tags = (c.tags || []).map((tag) => tag.trim()).filter(Boolean);
            const subtitle = c.subtitle?.trim();
            const categoryLabels = tags.length ? tags : subtitle ? [subtitle] : [];
            const bookable = isBookable(c);
            const selected = selectedSchedule === c.scheduleid;
            const isPre = c.schedule_status === -3;
            const isBooked = c.schedule_status === 4;
            const actionLabel = selected
              ? t("page.selected")
              : isPre
                ? c.tips || meta.label
                : isBooked
                  ? t("page.booked")
                  : bookable
                    ? t("page.select")
                    : meta.label;
            const parsed = isPre ? parseDateTimeLimit(c.date_time_limit) : null;
            const openTime =
              parsed && selectedDate
                ? dayjs(selectedDate)
                    .subtract(parsed.daysBefore, "day")
                    .hour(parsed.hour)
                    .minute(0)
                    .second(0)
                : null;

            return (
              <List.Item
                style={
                  selected
                    ? {
                        background: "#eff6ff",
                        borderRadius: 8,
                        padding: "8px 12px",
                      }
                    : { padding: "8px 12px" }
                }
                actions={[
                  <Button
                    key="sel"
                    size="small"
                    type={selected ? "default" : "primary"}
                    disabled={!bookable}
                    style={{
                      maxWidth: 230,
                      height: "auto",
                      whiteSpace: "normal",
                      textAlign: "center",
                    }}
                    onClick={() => onSelectCourse(c.scheduleid)}
                  >
                    {actionLabel}
                  </Button>,
                ]}
              >
                <List.Item.Meta
                  avatar={
                    <Avatar src={c.icon} size={52}>
                      {(c.teachername || "?").slice(0, 1)}
                    </Avatar>
                  }
                  title={c.projectname}
                  description={
                    <div>
                      <div className="muted">
                        {c.start_hour}-{c.end_hour} · {c.teachername} ·{" "}
                        {c.roomname}
                      </div>
                      <div className="course-tags">
                        <Tag className="course-tag-status" color={tagColor(meta.tone)}>{meta.label}</Tag>
                        {c.schedule_status !== -2 && (
                          <Tag className="course-tag-capacity" color={Number(c.left) <= 0 ? "red" : "green"}>
                            {t("page.capacity", { left: c.left, total: c.maxstudent })}
                          </Tag>
                        )}
                        {categoryLabels.map((label) => (
                          <Tag className="course-tag-category" key={label}>{label}</Tag>
                        ))}
                        {Number(c.is_payfor) === 1 && (
                          <Tag className="course-tag-price" color="gold">{t("page.paid", { price: c.price })}</Tag>
                        )}
                        {String(c.has_video) === "1" && (
                          <Tag className="course-tag-preview" color="blue">{t("page.preview")}</Tag>
                        )}
                        {openTime && (
                          <Tag className="course-tag-opening-time" color="geekblue">
                            {t("page.openTime", { time: openTime.format("MM-DD HH:mm") })}
                          </Tag>
                        )}
                      </div>
                    </div>
                  }
                />
              </List.Item>
            );
          }}
        />
      </Card>

      {selectedSchedule !== null && (
        <Card className="section" size="small" title={t("page.cardStep")}>
          {detailLoading ? (
            <Flex justify="center" style={{ padding: 24 }}>
              <Spin />
            </Flex>
          ) : (
            <>
              {courseInfo && (
                <div className="detail-head">
                  <Avatar src={courseInfo.teacher_icon} size={44}>
                    {(courseInfo.teacher || "?").slice(0, 1)}
                  </Avatar>
                  <div>
                    <div style={{ fontWeight: 600 }}>
                      {courseInfo.projectname}
                    </div>
                    <div className="muted">
                      {courseInfo.date} {courseInfo.start_hour}-
                      {courseInfo.end_hour} · {courseInfo.teacher} ·{" "}
                      {courseInfo.roomname}
                    </div>
                    {courseInfo.cancle_txt && (
                      <div className="muted">{courseInfo.cancle_txt}</div>
                    )}
                    {String(courseInfo.has_video) === "1" &&
                      courseInfo.video_url && (
                        <a
                          href={courseInfo.video_url}
                          target="_blank"
                          rel="noreferrer"
                        >{t("page.viewPreview")}</a>
                      )}
                  </div>
                </div>
              )}

              <div className="muted" style={{ margin: "8px 0" }}>{t("page.availableCards")}</div>
              {cards.length === 0 ? (
                <Alert type="error" showIcon message={t("page.noCards")} />
              ) : (
                <Radio.Group
                  value={selectedCard}
                  onChange={(e) => setSelectedCard(String(e.target.value))}
                  style={{ width: "100%" }}
                >
                  <Space direction="vertical" style={{ width: "100%" }}>
                    {cards.map((cd) => (
                      <Radio key={cd.cardid} value={String(cd.cardid)}>
                        {cd.cardname}
                        <span className="muted" style={{ marginLeft: 8 }}>
                          {t("page.cardUsage", { price: cd.price, unit: cd.unit, max: cd.max_appoint_num })}
                        </span>
                      </Radio>
                    ))}
                  </Space>
                </Radio.Group>
              )}

              <Input
                value={remarks}
                onChange={(e) => setRemarks(e.target.value)}
                placeholder={t("page.remarks")}
                style={{ marginTop: 12 }}
              />
              <Button
                type="primary"
                style={{ marginTop: 16 }}
                loading={busy}
                disabled={!selectedCard}
                onClick={onBook}
              >
                {t("page.confirmBooking")}
                {selectedCardObj
                  ? t("page.cardDeduction", { price: selectedCardObj.price, unit: selectedCardObj.unit })
                  : ""}
              </Button>
              <div
                style={{
                  display: "flex",
                  gap: 8,
                  marginTop: 12,
                  flexWrap: "wrap",
                  alignItems: "center",
                }}
              >
                <DatePicker
                  showTime={{ format: "HH:mm:ss" }}
                  format="YYYY-MM-DD HH:mm:ss"
                  value={scheduleTime}
                  onChange={(v) => setScheduleTime(v)}
                  placeholder={t("page.schedulePlaceholder")}
                  style={{ width: 250 }}
                  disabledDate={(d) =>
                    !!d && d.isBefore(dayjs().subtract(1, "day"), "day")
                  }
                />
                <Button
                  loading={busy}
                  disabled={!selectedCard || !scheduleTime}
                  onClick={onSchedule}
                >{t("page.schedule")}</Button>
              </div>
              <div className="muted" style={{ marginTop: 6 }}>
                {t("page.scheduleHint")}
              </div>
            </>
          )}
        </Card>
      )}
      <Card
        className="section"
        size="small"
        title={t("page.tasksStep")}
        extra={
          <Button size="small" onClick={loadTasks} loading={tasksLoading}>{t("page.refresh")}</Button>
        }
      >
        {tasks.length === 0 ? (
          <Empty
            description={t("page.noTasks")}
            image={Empty.PRESENTED_IMAGE_SIMPLE}
          />
        ) : (
          <List
            size="small"
            dataSource={tasks}
            renderItem={(x) => {
              const st = TASK_STATUS[x.status] || {
                label: x.status,
                color: "default",
              };
              const live = x.status === "pending" || x.status === "running";
              const detail = [
                x.cardname || t("page.cardFallback", { id: x.cardid }),
                t("page.deduction", { amount: x.ammount }),
                t("page.attempts", { count: x.attempts, max: x.max_attempts }),
                x.appointid ? t("page.appointmentId", { id: x.appointid }) : "",
                x.last_error,
              ]
                .filter(Boolean)
                .join(t("page.separator"));
              return (
                <List.Item
                  actions={[
                    <Tag key="s" color={st.color}>
                      {st.label}
                    </Tag>,
                    live ? (
                      <Button
                        key="c"
                        size="small"
                        danger
                        onClick={() => onCancelTask(x.id)}
                      >{t("page.cancel")}</Button>
                    ) : null,
                  ].filter(Boolean)}
                >
                  <List.Item.Meta
                    title={
                      dayjs(x.run_at).format("MM-DD HH:mm:ss") +
                      t("page.separator") +
                      (x.projectname || t("page.courseFallback", { id: x.scheduleid }))
                    }
                    description={<div className="muted">{detail}</div>}
                  />
                </List.Item>
              );
            }}
          />
        )}
      </Card>
      <AIChat />
    </div>
  );
}
