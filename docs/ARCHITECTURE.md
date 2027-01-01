# 系统架构与设计规范

## 1. 核心闭环：从事件感知到主动执行

```text
[小米手机端 (android/)]                           [管家大脑 (server/)]
  ├─ NotificationMonitorService (白名单通知)  ───HTTP/POST──▶  /api/v1/events
  ├─ FloatingDotService (悬浮球主动输入)      ───HTTP/POST──▶  /api/v1/events
  │                                                            │
  │                                                      [Planner + Memory + Rules]
  │                                                       ├─ L1 自动处理（记录记忆/后台监控）
  │                                                       ├─ L2 需确认（生成方案 A/B，挂起任务）
  │                                                       └─ L3 定时调度（到点/出发前复查）
  │                                                            │
  ◀── WebSocket (/ws/device) / 轮询拉取 ───────────────────────┘
  │
  ├─ SHOW_PLAN_NOTIFICATION (通知栏快捷选方案A/B + App内卡片)
  │     └── 用户点选后 POST /api/v1/tasks/{id}/choose
  ├─ SET_ALARM (Android AlarmClock Intent 直接设小米闹钟)
  ├─ SHOW_REMINDER (高优先级到点提醒)
  └─ CALL_SUPER_XIAOAI (AccessibilityService 唤醒超级小爱注入文本)
```

---

## 2. 仿 ChatGPT Dots 的分级自治规则（Autonomy Rules）

| 级别 | 名称 | 触发场景举例 | 系统行为 |
| :--- | :--- | :--- | :--- |
| **L1** | `AUTO`（自动静默） | 快递取件码通知、一般备忘记录、出发前后台定时检查 | 不弹窗打扰，静默存入记忆或按时间触发检查 |
| **L2** | `ASK_APPROVAL`（方案审批） | 买到高铁/机票需要制定出行计划、聚餐/会议冲突调整、需要对外发消息或调用高权限系统动作 | 生成 2~3 个方案，任务置为 `waiting_approval`，向手机推送带快捷按钮的审批卡片 |
| **L3** | `SCHEDULED`（定时与条件触发） | 用户选定方案后生成的“睡前提醒”“出发前复查”“到点出门闹钟” | 由后端调度器按时间触发，自动向手机下发闹钟/提醒/小爱指令 |

---

## 3. 与超级小爱的职责分工（不重复造轮子）

1. **管家大脑负责**：跨天任务状态机、长期个人记忆（常住地址/出行习惯）、多方案生成、后台定时巡检、动态改期建议。
2. **安卓本地 Intent 优先负责**：设闹钟（`AlarmClock.ACTION_SET_ALARM`）、通知栏方案按钮、悬浮球快速录入、到点强提醒——无需拉起超级小爱，速度更快且不占前台界面。
3. **超级小爱无障碍桥接负责兜底**：当任务明确需要调用小米生态特权（例如小米 A2A 联动微信操作、复杂系统设置或米家语音联动）时，下发 `CALL_SUPER_XIAOAI` 指令，由 `SuperXiaoAiBridgeService` 自动唤起并代输入执行。

---

## 4. 与服务器已有项目安全共存方案

1. **网络与端口隔离**：Docker 默认仅监听 `127.0.0.1:18790`（冷门端口），不直接暴露宿主机公网端口，不与现有项目冲突。
2. **反向代理**：复用服务器现有的 Nginx 或 Caddy，通过单独子域名（推荐）或路径前缀反代到 `127.0.0.1:18790`（需透传 WebSocket Upgrade 头）。
3. **资源限制**：在 `docker-compose.yml` 中配置 `mem_limit: 512m`，Python FastAPI + SQLite 在空闲期内存占用通常在 60~120MB 之间。
4. **认证与数据隐私**：所有 REST 与 WebSocket 接口强制校验 `JARVIS_API_TOKEN`；手机端通知监听严格走包名 + 关键词白名单过滤，敏感个人通知绝不上传。
