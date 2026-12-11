# Frontend (Next.js + TypeScript + Ant Design)

App Router + 客户端页面。`next.config.mjs` 把 `/api/*` 代理到后端(`http://127.0.0.1:8000`,
可用 `BACKEND_URL` 覆盖),浏览器同源、无 CORS。UI 用 **Ant Design v5**,SSR 样式经
`@ant-design/nextjs-registry` 注入。

## 安装 / 运行

```powershell
cd frontend
npm install            # 慢可加 --registry https://registry.npmmirror.com
npm run dev            # http://localhost:3000
npm run build          # 生产构建(含类型检查)
npm run start          # 运行生产构建
npm run typecheck      # tsc --noEmit
```

先启动后端,再 `npm run dev`。

## 页面流程

1. 登录:手机号 + 密码 → `session_token`(localStorage)。
2. **选择分店**:`Select`,来自 `/api/branches`;默认选中登录返回的店,显示地址/电话。
   选定后,月历/课表/详情/预约所有请求都会带上该 `branchid`。
3. 选择日期:`DatePicker` 或点选有排课的日期标签。
4. 选择课程:列表显示老师头像(`icon`)、状态/余量标签,附过滤条件。`-3` 的课程按钮显示接口 `tips` 并给出 `开放 MM-DD HH:mm` 标签,`4` 文案为 已预约。
5. 选卡并预约:单选卡(显示"每次扣 X 次/课时") → 确认预约(按钮上会回显本次扣减) → 返回预约号。
   扣课时数取所选卡的 `price`,上课日期取详情的 `course.date`(`MM-DD`);v3 机构同步返回预约号,legacy 机构由后端轮询后返回。
6. **定时抢约任务**:在卡片 4 里用 `DatePicker showTime` 自选触发时刻 → 「定时抢约」建任务;卡片 5 列出任务状态(待执行/执行中/已成功/已失败/已取消)、重试次数、预约号或失败原因,可取消。有未完成任务时每 4 秒自动刷新。
   时间按浏览器时区经 `dayjs().toISOString()` 转成 UTC 发送,时区不会错。

## 过滤条件(第 4 步工具栏)

- 仅看可约(`Switch`)、标签/老师/教室(`Select`,选项由当日课程动态派生)、重置。

## 关键约定

- 开放时间由 `date_time_limit`(`A:B:C`)推算:`上课日 − max(A,B) 天 的 C 时`,`C=24` 记作 0 点;规则集中在 `parseDateTimeLimit()` 一处,样本不符时改这里(详见根 README)。
- `schedule_status` 语义集中在 `lib/api.ts` 的 `STATUS_MAP`:`-3 未到开放时间 / -2 已结束 / -1 已截止 / 0 已约满 / 1 可预约 / 4 已预约`;只有 `1` 且 `left>0` 可选。
- 分店 id 即 `/org/orglist` 返回项的 `id`(`branchid`)。

## 结构

- `app/layout.tsx`(AntdRegistry+Providers)、`app/providers.tsx`(中文 locale/主题)
- `app/page.tsx`(主流程,client)、`app/globals.css`(辅助布局样式)
- `lib/api.ts`:带 `X-Session-Token` 的请求封装、全部类型(含 `BookingTask`)、`withBranch()` 附加分店参数