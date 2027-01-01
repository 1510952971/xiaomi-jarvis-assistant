# 小米手机个人智能管家（Jarvis Dot + 超级小爱桥接）

面向**小米安卓手机（HyperOS / MIUI）**的个人主动式 AI 管家，结合了 **ChatGPT Dots 风格的后台常驻代理** 与 **小米本地执行器 / 超级小爱无障碍桥接**：

- **主动感知**：监听白名单通知（12306、航旅纵横、短信、菜鸟/丰巢等）或主动对话/分享输入。
- **大脑规划与分级自治（Dot Brain）**：结合个人长期记忆，在后台生成 2~3 套备选方案（如地铁 vs 打车出行方案），挂起等待你确认；高风险/需决策任务必问你，低风险任务自动静默记录与巡检。
- **闭环执行与到点提醒**：你点击确认方案后，自动下发小米手机设闹钟（`AlarmClock`）、写入提醒时间线，并在出发前复查状态或必要时通过无障碍服务唤醒**超级小爱**完成系统级/生态内操作。
- **一处代码，两端通吃**：支持先在 Mac 本地联调，也自带 Docker + Nginx 反代配置，可安全挂载到你已有的云服务器上与其他项目共存（默认绑定 `127.0.0.1:18790`，独立容器与内存上限）。

---

## 目录结构

- `docs/ARCHITECTURE.md`：整体架构、数据流、自治规则（L1/L2/L3）与服务器共存隔离说明
- `server/`：Python FastAPI 管家大脑（OpenAI 兼容接口 + SQLite 记忆与任务状态机 + 后台定时调度 + WebSocket 下发 + Docker 部署配置）
- `android/`：小米手机轻量客户端（Kotlin，包含白名单通知监听、桌面悬浮球、方案审批通知/卡片、系统闹钟执行器、超级小爱无障碍桥接）

---

## Mac 本地联调

在可信局域网内用 Python 3.11 或更新版本启动后端。首次配置从仓库根目录执行：

```bash
cd server
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
chmod 600 .env
openssl rand -hex 32
```

把生成的随机值填入 `server/.env` 的 `JARVIS_API_TOKEN`，然后在 `server/` 运行 `python -m app.main`。默认监听 `0.0.0.0:18790`。手机与 Mac 连接同一个可信 Wi-Fi，手机填写 `http://<Mac 局域网 IP>:18790` 和同一个 Token。若 Mac 启用了入站防火墙，允许该局域网连接。局域网 HTTP 会明文传输请求，只用于本地联调。

```bash
curl -fsS http://127.0.0.1:18790/health
python -m pytest -v
```

## 云服务器部署

使用宿主机现有的 Nginx，通过独立的 HTTPS 域名转发请求。Compose 将后端仅发布到宿主机 `127.0.0.1:18790`，容器内存限制为 `512m`。部署前确认该端口未被占用。

在 Linux 服务器的仓库根目录执行以下命令，然后替换云端 `server/.env` 中的 `JARVIS_API_TOKEN`。云端使用单独生成的 Token。

```bash
cd server
cp -n .env.example .env
chmod 600 .env
openssl rand -hex 32
sudo install -d -m 0700 -o 18790 -g 18790 ./data
```

镜像以非 root 用户 `18790:18790` 运行。宿主机 `server/data/` 挂载到容器的 `/app/data/`，Compose 要求该目录预先存在。SQLite 需要在这里写入 `jarvis.db` 及其 WAL 和 SHM 文件。如果导入了旧库，启动前把这个专用数据目录内的现有文件也交给该用户，例如在 `server/` 执行 `sudo chown -R 18790:18790 ./data`。[Docker Compose 挂载配置](https://docs.docker.com/reference/compose-file/services/#volumes)

```bash
docker compose config --quiet
docker compose up -d --build
docker compose exec jarvis id
docker compose exec jarvis test -w /app/data
curl -fsS http://127.0.0.1:18790/health
```

将 [Nginx 示例](server/deploy/nginx-jarvis.conf.example) 放入现有的 `http` 配置中，例如通过 `conf.d` 引入。替换示例中的域名和证书路径，确认域名解析到服务器，然后执行 `sudo nginx -t && sudo nginx -s reload`。示例保留 REST 请求路径，并在精确的 `/ws/device` 路径上用 HTTP/1.1 转发 WebSocket 升级头。后端继续校验 Bearer Token。[Nginx WebSocket 转发文档](https://nginx.org/en/docs/http/websocket.html)

用 `curl -fsS https://jarvis.example.com/health` 验证公网入口，并用手机验证带 Token 的请求与 WebSocket 连接。手机填写 `https://jarvis.example.com`（替换为实际域名）和云端 Token，点击「保存并连接」。Mac 与云端各自保存任务和记忆，切换地址会切换所查看的数据库。手机操作与故障排查见 [安卓端指南](android/README.md)。

## 后端环境变量

| 环境变量 | 默认值与用途 |
| --- | --- |
| `JARVIS_API_TOKEN` | 开发示例为 `dev-jarvis-token`，联调和部署时替换；安卓客户端填写同一值 |
| `JARVIS_HOST` | 默认 `0.0.0.0`；Compose 固定为容器内的 `0.0.0.0` |
| `JARVIS_PORT` | 默认 `18790`；Compose 固定为 `18790`，宿主机仅发布到回环地址 |
| `JARVIS_DB_PATH` | 本地默认 `./data/jarvis.db`；Compose 固定为 `/app/data/jarvis.db` |
| `OPENAI_BASE_URL` | 默认 `https://api.openai.com/v1`；可填写其他 OpenAI 兼容服务的基础 URL |
| `OPENAI_API_KEY` | 默认留空，使用本地规则解析 |
| `OPENAI_MODEL` | 默认 `gpt-4o-mini`；按所用服务填写模型名 |
| `SCHEDULER_POLL_SECONDS` | 默认 `5` 秒；控制后端检查到期作业的间隔 |

## API 与设备连接

| 方法 | 路径 |
| --- | --- |
| GET | `/health`（健康检查，无需 Token） |
| POST | `/api/v1/events` |
| GET | `/api/v1/tasks`、`/api/v1/tasks/{task_id}` |
| POST | `/api/v1/tasks/{task_id}/choose`、`/api/v1/tasks/{task_id}/replan`、`/api/v1/tasks/{task_id}/cancel` |
| GET | `/api/v1/memory`、`/api/v1/rules` |
| PUT | `/api/v1/memory/{key}`、`/api/v1/rules/{rule_id}` |
| DELETE | `/api/v1/memory/{key}` |
| GET | `/api/v1/device/actions` |
| POST | `/api/v1/device/actions/{action_id}/ack` |
| WebSocket | `/ws/device` |

`/api/v1/*` 请求与安卓 WebSocket 握手都使用 `Authorization: Bearer <JARVIS_API_TOKEN>`。WebSocket 服务端仍兼容旧客户端的 `token` 查询参数。安卓客户端使用请求头，避免在 URL 中传递凭据。
