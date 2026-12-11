# Backend

## 配置

所有运行配置从 `backend/.env` 读取，模板位于 `backend/tests/.env.example`。

必填配置包括第三方服务、机构列表、CORS、数据库、TLS 和定时任务参数。`ORG_OPTIONS` 是 JSON 数组，每个机构至少包含 `orgid`、`name`、`base`、`appid`、`mp_version` 和 `profile`；v3 机构还应配置 `language`。

缺少必填配置或格式错误时，应用启动失败。

## 运行

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
```

## 本地化

后端中文文本位于 `app/locales/zh-CN.yaml`，通过 `app.locales.loader.t()` 读取。
