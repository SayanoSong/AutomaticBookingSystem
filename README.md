# AutomaticBookingSystem

基于 FastAPI 和 Next.js 的课程查询与预约系统，支持 legacy 和 v3 两代第三方接口。

## 启动

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

```powershell
cd frontend
npm install
npm run dev
```

后端配置写入 `backend/.env`，模板位于 `backend/tests/.env.example`。

## 主要接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/login` | 登录并创建会话 |
| GET | `/api/orgs` | 获取机构列表 |
| GET | `/api/branches` | 获取分店列表 |
| GET | `/api/month` | 获取可预约日期 |
| GET | `/api/day` | 获取课程列表 |
| POST | `/api/book` | 提交预约 |
| GET | `/api/tasks` | 获取定时预约任务 |

## 后端结构

```text
backend/app/
├── clients/       第三方接口客户端
├── locales/       后端本地化 YAML
├── routers/       HTTP 路由
├── storage/       数据库和会话存储
├── tasks/         定时任务和调度器
├── config.py      环境配置
└── main.py        应用入口
```

`legacy` 使用 guid 轮询；`v3` 同步返回预约号，并使用不同的请求体。机构配置通过 `ORG_OPTIONS` 提供。

## 测试

```powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
```
