const TOKEN_KEY = "abs_session_token";

import { t } from '@/locales/zh-CN';

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface ChatResource {
  type: "video";
  scheduleid: string;
  branchid: string;
  url: string;
}

export function getToken(): string {
  if (typeof window === "undefined") return "";
  return localStorage.getItem(TOKEN_KEY) || "";
}

export function setToken(token: string): void {
  if (typeof window === "undefined") return;
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export interface LoginResponse {
  session_token: string;
  username: string;
  branchname: string;
  orgid: string;
  branchid: string;
  userid: string;
}

export interface OrgOption {
  orgid: string;
  name: string;
  profile?: "legacy" | "v3";
}

export interface MonthDay {
  date: string;
  week: string | number;
  is_has_schedule: number;
}

export type ScheduleStatus = -3 | -2 | -1 | 0 | 1 | 3 | 4 | 6;

export interface Course {
  scheduleid: number;
  projectname: string;
  teachername: string;
  teacherid?: number;
  roomname: string;
  start_hour: string;
  end_hour: string;
  left: number;
  maxstudent: number;
  minstudent: number;
  tags: string[];
  subtitle?: string;
  is_payfor: number;
  price: string;
  schedule_status: number;
  showtype?: number;
  difficulty_level?: number;
  consume_num?: number;
  has_video?: string | number;
  icon?: string;
  video_icon?: string;
  tips?: string;
  date_time_limit?: string;
}

export interface Branch {
  branchid: string;
  name: string;
  address: string;
  telphone: string;
  photo: string;
  expirydate?: string | number;
  is_expire?: string | number;
}

export interface OrgList {
  orgname: string;
  branches: Branch[];
}

export interface UserCard {
  cardid: string;
  cardname: string;
  price: number | string;
  unit: string;
  max_appoint_num: number;
  is_need_sign_contract?: string | number;
}

export interface CourseHead {
  projectname?: string;
  teacher?: string;
  teacherid?: number;
  teacher_icon?: string;
  project_icon?: string;
  date?: string;
  start_hour?: string;
  end_hour?: string;
  roomname?: string;
  has_video?: string | number;
  video_url?: string;
  cancle_txt?: string;
  projectid?: number;
  is_payfor?: string | number;
  price?: string | number;
  is_cancle_limit?: number;
}

export interface CourseDetail {
  course?: CourseHead;
  user_cards?: UserCard[];
  is_cancle_limit?: number;
}

export interface BookResult {
  status: number;
  appointid: number;
  consumeid: number;
  info: string;
  date_num: number;
  // from /tuancourse/appointsuccess (verified against 2587_Full.txt, v3 only)
  appoint_status?: number;
  consume_num?: string;
  cardleft?: string;
  date_str?: string;
  projectname?: string;
  teachername?: string;
  roomname?: string;
  schedule_id?: number;
  raw?: Record<string, unknown>;
}

export interface StatusMeta {
  label: string;
  tone: "ok" | "bad" | "warn" | "muted";
  bookable: boolean;
}

// schedule_status semantics (observed/inferred from captures):
const STATUS_MAP: Record<number, StatusMeta> = {
  [-3]: { label: t('status.unavailable'), tone: "muted", bookable: false },
  [-2]: { label: t('status.ended'), tone: "muted", bookable: false },
  [-1]: { label: t('status.cancelled'), tone: "warn", bookable: false },
  [0]: { label: t('status.full'), tone: "bad", bookable: false },
  [1]: { label: t('status.available'), tone: "ok", bookable: true },
  [3]: { label: t('status.queued'), tone: "warn", bookable: false },
  [4]: { label: t('status.booked'), tone: "ok", bookable: false },
  [6]: { label: t('status.suspended'), tone: "warn", bookable: false },
};
export function statusMeta(status: number): StatusMeta {
  return (
    STATUS_MAP[status] ?? { label: t('status.unknown'), tone: "muted", bookable: false }
  );
}

export function isBookable(c: Course): boolean {
  return statusMeta(c.schedule_status).bookable && Number(c.left) > 0;
}

/**
 * INFERRED rule from 3 samples; not fully verified:
 *   date_time_limit = "A:B:C"  ->  open at (courseDate - max(A,B) days) at hour C, C==24 means 00:00.
 * Returns null when unparseable. Adjust here if more data disproves it.
 */
export interface BookingOpen {
  daysBefore: number;
  hour: number;
}

export function parseDateTimeLimit(limit?: string): BookingOpen | null {
  if (!limit) return null;
  const parts = limit.split(":");
  if (parts.length !== 3) return null;
  const a = Number(parts[0]);
  const b = Number(parts[1]);
  const c = Number(parts[2]);
  if ([a, b, c].some((n) => Number.isNaN(n))) return null;
  const daysBefore = Math.max(a, b);
  if (daysBefore < 0) return null;
  const hour = c === 24 ? 0 : c;
  if (hour < 0 || hour > 23) return null;
  return { daysBefore, hour };
}

function withBranch(path: string, branchid?: string): string {
  return branchid
    ? path +
        (path.includes("?") ? "&" : "?") +
        "branchid=" +
        encodeURIComponent(branchid)
    : path;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options.headers as Record<string, string>) || {}),
  };
  const token = getToken();
  if (token) headers["X-Session-Token"] = token;

  const res = await fetch(path, { ...options, headers });
  let data: Record<string, unknown> = {};
  try {
    data = await res.json();
  } catch {
    data = {};
  }
  if (!res.ok) {
    throw new Error((typeof data.detail === "string" && data.detail) || t("requestFailed") + " " + res.status);
  }
  return data as T;
}

export type TaskStatus =
  | "pending"
  | "running"
  | "success"
  | "failed"
  | "cancelled";

export interface BookingTask {
  id: number;
  scheduleid: string;
  cardid: string;
  cardname: string;
  projectname: string;
  teachername: string;
  course_date: string;
  date_num: number;
  ammount: number;
  status: TaskStatus;
  /** user-chosen trigger instant, UTC ISO */
  run_at: string;
  next_run_at: string;
  attempts: number;
  max_attempts: number;
  retry_seconds: number;
  appointid: string;
  last_error: string;
  result?: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface TaskCreatePayload {
  scheduleid: string;
  cardid: string;
  run_at: string;
  branchid?: string;
  date_num?: number;
  ammount?: number;
  price?: string;
  remarks?: string;
  cardname?: string;
  projectname?: string;
  teachername?: string;
  course_date?: string;
  max_attempts?: number;
  retry_seconds?: number;
}

export const api = {
  chat: (messages: ChatMessage[], signal?: AbortSignal) =>
    request<{ info: { content: string; model: string; resources?: ChatResource[] } }>("/api/ai/chat", {
      method: "POST",
      body: JSON.stringify({ messages }),
      signal,
    }),
  login: (mobile: string, pwd: string, orgid?: string) =>
    request<LoginResponse>("/api/login", {
      method: "POST",
      body: JSON.stringify({ mobile, pwd, orgid }),
    }),
  logout: () => request<{ status: string }>("/api/logout", { method: "POST" }),
  orgs: () => request<{ info: OrgOption[] }>("/api/orgs"),
  branches: () => request<{ info: OrgList }>("/api/branches"),
  month: (startdate: string, branchid?: string) =>
    request<{ info: MonthDay[] }>(
      withBranch(
        "/api/month?startdate=" + encodeURIComponent(startdate),
        branchid,
      ),
    ),
  day: (date: string, branchid?: string) =>
    request<{ info: Course[] }>(
      withBranch("/api/day?date=" + encodeURIComponent(date), branchid),
    ),
  course: (scheduleid: number | string, branchid?: string) =>
    request<{ info: CourseDetail }>(
      withBranch(
        "/api/course/" + encodeURIComponent(String(scheduleid)),
        branchid,
      ),
    ),
  tasks: () =>
    request<{ info: BookingTask[]; stats: Record<string, number> }>(
      "/api/tasks",
    ),
  createTask: (payload: TaskCreatePayload) =>
    request<{ info: BookingTask }>("/api/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  cancelTask: (id: number) =>
    request<{ status: string }>("/api/tasks/" + id, { method: "DELETE" }),
  book: (payload: {
    scheduleid: string;
    cardid: string;
    ptypeid?: number;
    date_num?: number;
    remarks?: string;
    branchid?: string;
    course_date?: string;
    price?: string;
    ammount?: number;
  }) =>
    request<{ info: BookResult }>("/api/book", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};

