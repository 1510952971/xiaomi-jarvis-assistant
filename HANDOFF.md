# 监督交接日志（HANDOFF）

> 记录每轮派单给 ChatGPT 桌面端的核心输入、产出摘要与两阶段验收结论，确保跨会话可追溯、可断点续跑。

## 记录模板

### [YYYY-MM-DD HH:MM] Task `<ID>` - `<任务标题>`
- **状态流转**：`pending` -> `in_progress` -> `done` / `rejected`
- **ChatGPT 会话模式**：`new` / `continue`（模型：`auto` / `thinking`）
- **改动文件**：`path/to/file`
- **阶段一验收（对齐 SPEC 与边界）**：通过 / 驳回（原因）
- **阶段二验收（构建 / Lint / 测试命令与结果）**：`command` -> exit 0
- **下一步动作**：<继续下一任务 / 返工要求>
