# 项目规范（SPEC）

> 本文件是整个项目的唯一事实来源（Single Source of Truth）。每次向 ChatGPT 桌面端派发原子任务前，监督者会提取相关约束注入指令，防止偏离设计。

## 1. 项目目标与范围
- **项目名称**：小米手机个人智能管家（Jarvis Dot + 超级小爱桥接）
- **核心目标**：为小米澎湃 OS 手机构建“外部管家大脑 + 本地桥接客户端”闭环系统。实现通知/悬浮球感知事件 -> 结合记忆生成多套可选方案并挂起审批 -> 用户确认后设小米闹钟、建立后台定时主动巡检与提醒 -> 需要生态/系统特权时通过无障碍桥接调用超级小爱。
- **非目标（本次不做）**：不做 Root/Xposed 逆向 Hook；不做跨 App 自动点击外卖/购物付款；不强依赖特定云厂商。

## 2. 技术栈与目录约定
- **后端（`server/`）**：Python 3.11+、FastAPI、Uvicorn、SQLite（`sqlite3` + WAL）、Pydantic v2、httpx（OpenAI 兼容接口 + 无 Key 时本地规则兜底）、pytest。
- **手机端（`android/`）**：Android Kotlin、Material 3、OkHttp（REST + WebSocket）、`NotificationListenerService`、`AccessibilityService`、`SYSTEM_ALERT_WINDOW` 悬浮球、`AlarmClock` Intent。
- **目录结构**：
  ```text
  README.md
  docs/ARCHITECTURE.md
  server/
    app/ (config.py, auth.py, db.py, llm.py, models.py, rules.py, planner.py, scheduler.py, ws.py, main.py, skills/, routers/)
    tests/
    deploy/
    Dockerfile, docker-compose.yml, requirements.txt
  android/
    app/src/main/java/com/jarvis/xiaomi/ (data/, executor/, service/, ui/)
    app/src/main/res/
  ```

## 3. 架构原则与红线
1. 每个任务只改动 `scope_files` 声明的文件，禁止顺手重构无关模块。
2. 所有核心逻辑必须附带可自动运行的测试或验证命令。
3. 严禁硬编码密钥、跳过错误处理或删改已有测试断言来凑通过。
4. 必须保持“与已有服务器其他项目安全共存”：Docker 默认仅绑定 `127.0.0.1:18790`、限制内存 `512m`、所有 `/api/v1/*` 与 `/ws/device` 强制校验 Bearer Token。

## 4. 关键接口契约
- `GET /health` -> `{"status": "ok", ...}`
- `POST /api/v1/events` (`notification` | `chat` | `share`) -> 返回 `{event_id, task_id, autonomy_level, status, summary, task}`
- `GET /api/v1/tasks`, `GET /api/v1/tasks/{id}`, `POST /api/v1/tasks/{id}/choose`, `POST /api/v1/tasks/{id}/cancel`
- `GET/PUT/DELETE /api/v1/memory`, `GET/PUT /api/v1/rules`
- `GET /api/v1/device/actions`, `POST /api/v1/device/actions/{id}/ack`, `WS /ws/device`
- 下发手机端动作类型：`SHOW_PLAN_NOTIFICATION`、`SET_ALARM`、`SHOW_REMINDER`、`CALL_SUPER_XIAOAI`。
