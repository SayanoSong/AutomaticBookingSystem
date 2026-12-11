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
  pending: { label: "待执行", color: "blue" },
  running: { label: "执行中", color: "processing" },
  success: { label: "已成功", color: "green" },
  failed: { label: "已失败", color: "red" },
  cancelled: { label: "已取消", color: "default" },
};

function weekLabel(w: string | number): string {
  const map: Record<string, string> = {
    "1": "一",
    "2": "二",
    "3": "三",
    "4": "四",
    "5": "五",
    "6": "六",
    "7": "日",
  };
  return "周" + (map[String(w)] || String(w));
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
        message.error("加载排课日期失败: " + (e as Error).message);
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
        setError("加载当日课程失败: " + (e as Error).message);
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
        if (alive) message.error("加载分店失败: " + (e as Error).message);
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
      message.success("已登录：" + (res.username || values.mobile));
    } catch (err) {
      setError("登录失败: " + (err as Error).message);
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
    message.info("已退出");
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
      setError("加载课程详情失败: " + (e as Error).message);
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
        d?.consume_num ? "扣 " + d.consume_num : "",
        d?.cardleft ? "剩 " + d.cardleft : "",
      ].filter(Boolean);
      setBookResult(
        "预约成功！预约号 " +
          (d?.appointid ?? "-") +
          (bits.length
            ? "（" + bits.join(" · ") + "）"
            : d?.info && d.info !== "预约成功"
              ? "（" + d.info + "）"
              : ""),
      );
      message.success("预约成功");
      resetCourseView();
      loadDay(selectedDate, branchId);
    } catch (e) {
      setError("预约失败: " + (e as Error).message);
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
      /* 任务列表是附属信息,失败不阻断主流程 */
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
        "已加入抢约计划:" + scheduleTime.format("MM-DD HH:mm:ss"),
      );
      setScheduleTime(null);
      loadTasks();
    } catch (e) {
      setError("创建定时抢约失败: " + (e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function onCancelTask(id: number) {
    try {
      await api.cancelTask(id);
      message.success("已取消任务 #" + id);
      loadTasks();
    } catch (e) {
      setError("取消任务失败: " + (e as Error).message);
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
          <div className="app-title">自动约课系统</div>
        </div>
        <Card className="login-card" title="登录">
          {error && (
            <Alert
              type="error"
              showIcon
              message={error}
              style={{ marginBottom: 16 }}
            />
          )}
          <Form form={form} layout="vertical" onFinish={onLogin}>
            <Form.Item label="机构">
              <Select
                placeholder="选择机构"
                value={selectedOrg || undefined}
                onChange={(v) => setSelectedOrg(String(v))}
                options={orgs.map((o) => ({ value: o.orgid, label: o.name }))}
              />
            </Form.Item>
            <Form.Item
              name="mobile"
              label="账号 / 手机号"
              rules={[{ required: true, message: "请输入手机号" }]}
            >
              <Input
                placeholder="请输入手机号"
                autoComplete="username"
                size="large"
              />
            </Form.Item>
            <Form.Item
              name="pwd"
              label="密码"
              rules={[{ required: true, message: "请输入密码" }]}
            >
              <Input.Password
                placeholder="请输入密码"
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
            >
              登录
            </Button>
          </Form>
          <div className="muted" style={{ marginTop: 12 }}>
            账号密码仅用于向后端换会话令牌，不会明文持久化在浏览器。
          </div>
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
        <div className="app-title">自动约课系统</div>
        <Space>
          <span className="muted">
            {user.branchname ? user.branchname + " · " : ""}
            {user.username}
          </span>
          <Button size="small" onClick={onLogout}>
            退出
          </Button>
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
          title="1. 选择分店"
          extra={orgName ? <span className="muted">{orgName}</span> : null}
        >
          <Select
            style={{ width: "100%" }}
            placeholder="选择分店"
            value={selectedBranch || undefined}
            onChange={(v) => setSelectedBranch(String(v))}
            options={branches.map((b) => ({
              value: b.branchid,
              label:
                b.name + (b.branchid === user.branchid ? "（默认店）" : ""),
            }))}
          />
          {currentBranch && (
            <div className="muted" style={{ marginTop: 8 }}>
              {currentBranch.address}
              {currentBranch.telphone ? " · " + currentBranch.telphone : ""}
            </div>
          )}
        </Card>
      )}

      <Card className="section" size="small" title="2. 选择日期">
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
          >
            刷新
          </Button>
        </Space>
        <div style={{ marginTop: 12 }}>
          <div className="muted" style={{ marginBottom: 8 }}>
            近期有排课的日期（点击快速选择）
          </div>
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
            {!monthDays.length && <span className="muted">暂无数据</span>}
          </Space>
        </div>
      </Card>

      <Card
        className="section"
        size="small"
        title={`3. 选择课程（${selectedDate}）`}
      >
        <div className="filters">
          <Space wrap size={[12, 8]}>
            <Space size={6}>
              <Switch
                size="small"
                checked={onlyBookable}
                onChange={setOnlyBookable}
              />
              <span>仅看可约</span>
            </Space>
            <Select
              allowClear
              placeholder="标签"
              style={{ width: 140 }}
              value={tagFilter}
              options={tagOptions}
              onChange={(v) => setTagFilter(v as string | undefined)}
            />
            <Select
              allowClear
              placeholder="老师"
              style={{ width: 140 }}
              value={teacherFilter}
              options={teacherOptions}
              onChange={(v) => setTeacherFilter(v as number | undefined)}
            />
            <Select
              allowClear
              placeholder="教室"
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
            >
              重置
            </Button>
          </Space>
        </div>
        <List
          loading={coursesLoading}
          dataSource={filteredCourses}
          locale={{
            emptyText: (
              <Empty
                description={
                  courses.length ? "没有符合条件的课程" : "当日没有可选课程"
                }
              />
            ),
          }}
          renderItem={(c) => {
            const meta = statusMeta(c.schedule_status);
            const bookable = isBookable(c);
            const selected = selectedSchedule === c.scheduleid;
            const isPre = c.schedule_status === -3;
            const isBooked = c.schedule_status === 4;
            const actionLabel = selected
              ? "已选"
              : isPre
                ? c.tips || meta.label
                : isBooked
                  ? "已预约"
                  : bookable
                    ? "选择"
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
                        <Tag color={tagColor(meta.tone)}>{meta.label}</Tag>
                        {c.schedule_status !== -2 && (
                          <Tag color={Number(c.left) <= 0 ? "red" : "green"}>
                            余 {c.left}/{c.maxstudent}
                          </Tag>
                        )}
                        {(c.tags || []).map((t) => (
                          <Tag key={t}>{t}</Tag>
                        ))}
                        {Number(c.is_payfor) === 1 && (
                          <Tag color="gold">需付费 {c.price}</Tag>
                        )}
                        {String(c.has_video) === "1" && (
                          <Tag color="blue">有预告</Tag>
                        )}
                        {openTime && (
                          <Tag color="geekblue">
                            开放 {openTime.format("MM-DD HH:mm")}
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
        <Card className="section" size="small" title="4. 选择消费卡并预约">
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
                        >
                          查看课程预告
                        </a>
                      )}
                  </div>
                </div>
              )}

              <div className="muted" style={{ margin: "8px 0" }}>
                可选的卡
              </div>
              {cards.length === 0 ? (
                <Alert type="error" showIcon message="该课程没有可用的卡" />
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
                          每次扣 {cd.price}
                          {cd.unit} · 最多约 {cd.max_appoint_num} 节
                        </span>
                      </Radio>
                    ))}
                  </Space>
                </Radio.Group>
              )}

              <Input
                value={remarks}
                onChange={(e) => setRemarks(e.target.value)}
                placeholder="备注（可选）"
                style={{ marginTop: 12 }}
              />
              <Button
                type="primary"
                style={{ marginTop: 16 }}
                loading={busy}
                disabled={!selectedCard}
                onClick={onBook}
              >
                确认预约
                {selectedCardObj
                  ? `（扣 ${selectedCardObj.price}${selectedCardObj.unit}）`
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
                  placeholder="自选抢约时间"
                  style={{ width: 250 }}
                  disabledDate={(d) =>
                    !!d && d.isBefore(dayjs().subtract(1, "day"), "day")
                  }
                />
                <Button
                  loading={busy}
                  disabled={!selectedCard || !scheduleTime}
                  onClick={onSchedule}
                >
                  定时抢约
                </Button>
              </div>
              <div className="muted" style={{ marginTop: 6 }}>
                到点由后端自动提交；被拒时按 1 秒间隔重试，最多 8
                次。时间以浏览器时区换算为 UTC 发送。
              </div>
            </>
          )}
        </Card>
      )}
      <Card
        className="section"
        size="small"
        title="5. 定时抢约任务"
        extra={
          <Button size="small" onClick={loadTasks} loading={tasksLoading}>
            刷新
          </Button>
        }
      >
        {tasks.length === 0 ? (
          <Empty
            description="暂无任务：选好课程与卡后，在上方指定抢约时间"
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
                x.cardname || "卡 " + x.cardid,
                "扣 " + x.ammount,
                "已试 " + x.attempts + "/" + x.max_attempts,
                x.appointid ? "预约号 " + x.appointid : "",
                x.last_error,
              ]
                .filter(Boolean)
                .join(" · ");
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
                      >
                        取消
                      </Button>
                    ) : null,
                  ].filter(Boolean)}
                >
                  <List.Item.Meta
                    title={
                      dayjs(x.run_at).format("MM-DD HH:mm:ss") +
                      " · " +
                      (x.projectname || "课程 " + x.scheduleid)
                    }
                    description={<div className="muted">{detail}</div>}
                  />
                </List.Item>
              );
            }}
          />
        )}
      </Card>
    </div>
  );
}
