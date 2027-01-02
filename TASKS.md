# 任务拆解与验收看板：小米手机个人智能管家

> 由 `task_ctl.py` 自动根据 `tasks.json` 生成。总计 **9** 项：已完成 `9` | 进行中 `0` | 待验收 `0` | 返工 `0` | 待办 `0` | 阻塞 `0`

| 状态 | ID | 阶段 | 任务标题 | 依赖 | 允许改动范围 | 尝试次数 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| [x] `done` | `T1` | backend-hardening | 后端状态机校验、出行解析增强与测试验证 | - | `server/app/planner.py`, `server/app/routers/tasks.py`, `server/app/skills/travel.py`, `server/tests/test_api_flow.py` | 1 |
| [x] `done` | `T2` | dot-proactive | 增强 Dot 后台主动时间线与动态改期（replan）能力 | T1 | `server/app/models.py`, `server/app/planner.py`, `server/app/routers/tasks.py`, `server/tests/test_scheduler.py` | 1 |
| [x] `done` | `T3` | android-bridge-polish | 优化小米端超级小爱无障碍桥接并发与自检能力 | T2 | `android/app/src/main/java/com/jarvis/xiaomi/service/SuperXiaoAiBridgeService.kt`, `android/app/src/main/java/com/jarvis/xiaomi/executor/DeviceActionExecutor.kt`, `android/app/src/main/java/com/jarvis/xiaomi/ui/MainActivity.kt`, `android/app/src/main/res/layout/activity_main.xml` | 1 |
| [x] `done` | `T4` | deploy-audit | 服务器共存部署检查与使用文档收尾 | T3 | `server/docker-compose.yml`, `server/deploy/nginx-jarvis.conf.example`, `README.md`, `android/README.md` | 1 |
| [x] `done` | `T5` | release-ci | 配置 GitHub 忽略规则与 APK 自动构建发布流水线 | T4 | `.gitignore`, `.github/workflows/build-apk.yml`, `android/app/build.gradle.kts`, `android/app/src/main/AndroidManifest.xml`, `android/app/src/main/java/com/jarvis/xiaomi/service/SuperXiaoAiBridgeService.kt`, `android/app/src/main/java/com/jarvis/xiaomi/executor/DeviceActionExecutor.kt`, `android/app/src/main/java/com/jarvis/xiaomi/ui/MainActivity.kt` | 1 |
| [x] `done` | `T6` | release-ci | 修复 GitHub Actions 中 Android SDK 安装步骤（sdkmanager not found） | T5 | `.github/workflows/build-apk.yml` | 1 |
| [x] `done` | `T7` | android-bugfix | 修复小米端无法拉起超级小爱、悬浮窗抢焦点导致无法打字及遮挡侧滑返回问题 | T6 | `android/app/src/main/AndroidManifest.xml`, `android/app/src/main/java/com/jarvis/xiaomi/service/SuperXiaoAiBridgeService.kt`, `android/app/src/main/java/com/jarvis/xiaomi/service/FloatingDotService.kt`, `android/app/src/main/java/com/jarvis/xiaomi/ui/MainActivity.kt`, `android/app/src/main/res/layout/view_floating_dot.xml` | 1 |
| [x] `done` | `T8` | android-xiaoai-fix | 禁止误拉起 Google、优先拉起超级小爱主对话界面并输出节点诊断信息 | T7 | `android/app/src/main/AndroidManifest.xml`, `android/app/src/main/java/com/jarvis/xiaomi/service/SuperXiaoAiBridgeService.kt`, `android/app/src/main/java/com/jarvis/xiaomi/executor/DeviceActionExecutor.kt`, `android/app/src/main/java/com/jarvis/xiaomi/ui/MainActivity.kt` | 1 |
| [x] `done` | `T9` | android-xiaoai-fix | 补全 com.miui.voiceassist 定向 ACTION_ASSIST 拉起与导出 Activity 诊断 | T8 | `android/app/src/main/java/com/jarvis/xiaomi/service/SuperXiaoAiBridgeService.kt`, `android/app/src/main/java/com/jarvis/xiaomi/executor/DeviceActionExecutor.kt`, `android/app/src/main/java/com/jarvis/xiaomi/ui/MainActivity.kt` | 1 |

## 任务详情

### [x] T1 · 后端状态机校验、出行解析增强与测试验证
- **目标**：审查并加固后端票务解析与任务状态机边界：1) choose_task_option 仅允许对 waiting_approval 状态任务执行，重复确认或已取消任务应抛出明确冲突状态（API 返回 409）；2) 增强 travel.py 对航班/高铁/时间（如明早/今晚/无年份日期/机场提前量与高铁提前量区分）的解析；3) 补充对应单元测试到 test_api_flow.py。
- **验收标准**：对 scheduled/cancelled/completed 任务重复调用 POST /api/v1/tasks/{id}/choose 返回 HTTP 409；航班（如 CA1502 / 浦东机场）与高铁使用不同默认缓冲时间，支持明早/今晚/带或不带冒号常见表达；新增单元测试覆盖状态冲突 409 与航班/明早时间解析，且全量 pytest 全部通过
- **验证命令**：`cd server && SSL_CERT_FILE=$(python3 -c 'import certifi; print(certifi.where())') .venv/bin/pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -q -r requirements.txt && .venv/bin/pytest -v`
- **备注 / 驳回原因**：两阶段验收通过：仅修改4个允许文件，19项pytest全部通过

### [x] T2 · 增强 Dot 后台主动时间线与动态改期（replan）能力
- **目标**：让后台管家更接近 ChatGPT Dot 的持续主动能力：1) 选定跨天出行方案后，除出发前30分钟复查与出发提醒外，增加“前夜 21:00 物品/天气提醒”定时任务（仅当该时间仍在未来且早于出发前2小时）；2) 新增 POST /api/v1/tasks/{task_id}/replan 接口，支持外部条件变化（如突发堵车/延误分钟数）后重新生成方案、取消旧 pending jobs 并置回 waiting_approval 推送新方案通知；3) 在 test_scheduler.py 补充测试。
- **验收标准**：跨天行程选定方案后自动生成 eve_reminder（前夜提醒）、pre_departure_check 与 departure_reminder；POST /api/v1/tasks/{task_id}/replan 能取消旧 pending scheduled_jobs，更新备选方案并下发新的 SHOW_PLAN_NOTIFICATION；test_scheduler.py 覆盖前夜提醒与 replan 流程，全量 pytest 通过
- **验证命令**：`cd server && "/Users/peng/Desktop/项目/omniMatrix AI/apps/api/.venv/bin/pytest" -v`
- **备注 / 驳回原因**：两阶段验收通过：仅修改4个允许文件，23项pytest全部通过

### [x] T3 · 优化小米端超级小爱无障碍桥接并发与自检能力
- **目标**：审查并优化小米安卓客户端核心稳定性与自检能力：1) SuperXiaoAiBridgeService 增加指令执行状态回调（不再假定立即成功）、单任务串行保护防止同时注入两条指令、正确回收 AccessibilityNodeInfo 防止泄漏；2) DeviceActionExecutor 调用超级小爱时挂起等待真实回执或超时反馈；3) MainActivity 增加“测试超级小爱桥接”与“自启动/省电策略说明”快捷跳转按钮。
- **验收标准**：SuperXiaoAiBridgeService 具备串行锁或队列防止并发覆盖，且在找不到输入框/发送按钮时回调真实失败原因；AccessibilityNodeInfo 遍历过程中合理释放临时节点引用；MainActivity 提供快捷自检入口且 XML 布局与 ViewBinding ID 一一对应
- **验证命令**：`python3 -c "import xml.etree.ElementTree as ET; ET.parse('android/app/src/main/AndroidManifest.xml'); ET.parse('android/app/src/main/res/layout/activity_main.xml'); print('XML OK')"`
- **备注 / 驳回原因**：两阶段验收通过：仅修改4个允许文件，实现串行指令保护、节点回收、6秒超时真实回执与小米自检入口，XML校验通过

### [x] T4 · 服务器共存部署检查与使用文档收尾
- **目标**：审查 server/docker-compose.yml、nginx-jarvis.conf.example、README.md 与 android/README.md 的一致性，补全 Docker 非 root 数据目录授权提示（UID 18790）与 Mac/云服务器切换说明，运行终验测试确认全部通过。
- **验收标准**：文档与实际环境变量、端口 18790、API 路径、Docker UID 18790 目录权限说明完全一致；Nginx 反代示例正确覆盖 REST 与 /ws/device WebSocket；全量 pytest 终验通过
- **验证命令**：`cd server && "/Users/peng/Desktop/项目/omniMatrix AI/apps/api/.venv/bin/pytest" -v`
- **备注 / 驳回原因**：两阶段验收通过：仅修改4个允许文件，23项pytest、docker compose config（含.env示例）及Android XML校验均通过

### [x] T5 · 配置 GitHub 忽略规则与 APK 自动构建发布流水线
- **目标**：为项目配置推送到 GitHub 并自动产出可下载 Android APK 安装包的流水线：1) 新增根目录 .gitignore（排除 .env、server/.venv、server/data/*.db、__pycache__、.pytest_cache、android/.gradle、android/**/build、.DS_Store 等）；2) 审查 android/ 全量资源与 Kotlin 代码是否存在会导致 Gradle assembleDebug 失败的问题（例如 Manifest icon/属性、依赖声明、Kotlin 编译问题）并修复；3) 新增 .github/workflows/build-apk.yml，使用 JDK 17 + Gradle 8.9 构建 :app:assembleDebug，将生成的 APK（重命名为 jarvis-xiaomi-debug.apk）上传为 Workflow Artifact 并通过 GITHUB_TOKEN 发布/更新到 GitHub Release（tag: latest-apk），同时跑后端 pytest 确保无回归。
- **验收标准**：.gitignore 正确排除虚拟环境、本地 .env、数据库文件与 Gradle 构建产物；.github/workflows/build-apk.yml 语法合法，包含 contents: write 权限并能构建 app-debug.apk 且发布到 Release 与 Artifact；android/ 清单、依赖与 Kotlin 代码经静态检查无阻断 assembleDebug 的明显问题，且后端 pytest 全量通过
- **验证命令**：`python3 -c "import yaml; yaml.safe_load(open('.github/workflows/build-apk.yml')); print('WORKFLOW_YAML_OK')" || python3 -c "import pathlib; t=pathlib.Path('.github/workflows/build-apk.yml').read_text(); assert 'assembleDebug' in t and 'jarvis-xiaomi-debug.apk' in t; print('WORKFLOW_OK')"`, `cd server && "/Users/peng/Desktop/项目/omniMatrix AI/apps/api/.venv/bin/pytest" -v`
- **备注 / 驳回原因**：两阶段验收通过：.gitignore、build-apk.yml与Android配置检查通过，23项pytest全绿

### [x] T6 · 修复 GitHub Actions 中 Android SDK 安装步骤（sdkmanager not found）
- **目标**：GitHub Actions run 53174375431 的 backend-tests 已通过，但 build-apk 在 ubuntu-24.04 上报错 `sdkmanager: command not found`。请修改 .github/workflows/build-apk.yml：在 Install Android SDK packages 前加入 android-actions/setup-android@v3（或使用 $ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager 并自动接受 licenses），确保能够成功安装 platforms;android-35 和 build-tools;35.0.0 并完成 :app:assembleDebug。如推送后发现 Kotlin/Gradle 还有编译问题，一并保持构建配置干净。
- **验收标准**：.github/workflows/build-apk.yml 显式通过 android-actions/setup-android@v3（或正确的 ANDROID_HOME cmdline-tools 路径）提供 sdkmanager 并自动接受协议；YAML 语法合法且保留 artifact 上传与 latest-apk Release 发布步骤
- **验证命令**：`python3 -c "import pathlib; t=pathlib.Path('.github/workflows/build-apk.yml').read_text(); assert 'setup-android' in t or 'cmdline-tools' in t; assert 'assembleDebug' in t; print('WORKFLOW_FIXED')"`
- **备注 / 驳回原因**：已加入 android-actions/setup-android@v3，WORKFLOW_FIXED 校验通过

### [x] T7 · 修复小米端无法拉起超级小爱、悬浮窗抢焦点导致无法打字及遮挡侧滑返回问题
- **目标**：根据真机实测反馈修复 android/ 的 3 个核心问题：1) 无法打开超级小爱：在 AndroidManifest.xml 添加 <queries>（声明 com.miui.voiceassist 与 ACTION_ASSIST / ACTION_VOICE_ASSIST / ACTION_VOICE_COMMAND），在 SuperXiaoAiBridgeService.launchSuperXiaoAi() 中依次尝试 ACTION_ASSIST（不强绑包名）、ACTION_VOICE_ASSIST（不强绑包名）、ACTION_VOICE_ASSIST+com.miui.voiceassist、CATEGORY_LAUNCHER+com.miui.voiceassist，且记录最后异常信息以便诊断；在 MainActivity 自启动说明中补充小米「后台弹出界面」权限跳转支持；2) 输入框无法打字：修复 FloatingDotService 点击打开面板按钮/外部区域后未恢复 FLAG_NOT_FOCUSABLE 的焦点泄漏 Bug，收起面板统一走 collapsePanel() 恢复 FLAG_NOT_FOCUSABLE；展开面板时用 FLAG_NOT_TOUCH_MODAL | FLAG_WATCH_OUTSIDE_TOUCH 并请求 etDotPrompt 焦点及弹出软键盘，点击外部自动收起；MainActivity 在 Manifest 中加上 windowSoftInputMode=adjustResize；3) 悬浮窗导致右侧边向左滑返回失效：将悬浮球折叠态尺寸缩小为 44dp 圆角按钮，并在初始定位和拖拽 ACTION_UP 后自动约束 x 坐标至少距离屏幕左右边缘 28dp（避开 HyperOS 侧边返回手势识别区），避免吞掉侧滑手势。
- **验收标准**：AndroidManifest.xml 包含针对 com.miui.voiceassist 及 ASSIST/VOICE_ASSIST 的 <queries> 声明，且 MainActivity 配置了 adjustResize；SuperXiaoAiBridgeService.launchSuperXiaoAi() 优先走系统默认 ACTION_ASSIST / ACTION_VOICE_ASSIST，并保留包名回退；FloatingDotService 所有收起路径（发送后、点打开面板、点外部区域）统一恢复 FLAG_NOT_FOCUSABLE 并更新 WindowManager 布局；展开时可正常弹出输入法打字；FloatingDotService 初始位置及拖拽结束后均保留 >= 28dp 左右边缘安全距离，不遮挡系统侧滑返回区；XML 校验通过
- **验证命令**：`python3 -c "import xml.etree.ElementTree as ET; ET.parse('android/app/src/main/AndroidManifest.xml'); ET.parse('android/app/src/main/res/layout/view_floating_dot.xml'); print('XML_OK')"`
- **备注 / 驳回原因**：两阶段验收通过：仅修改5个Android文件，修复超级小爱queries与Intent回退、悬浮窗FLAG_NOT_FOCUSABLE释放与软键盘、以及28dp边缘避让，XML校验通过

### [x] T8 · 禁止误拉起 Google、优先拉起超级小爱主对话界面并输出节点诊断信息
- **目标**：修复真机反馈的两个超级小爱桥接问题：1) 禁止误拉起 Google：在 AndroidManifest.xml 的 <queries> 中只保留 com.miui.voiceassist 包声明（移除不限定包名的 ASSIST/VOICE_ASSIST/VOICE_COMMAND intent 查询），在 SuperXiaoAiBridgeService.launchSuperXiaoAi() 中严格对所有 Intent 调用 .setPackage("com.miui.voiceassist")；2) 解决拉起「我在听」语音胶囊后找不到文字输入框的问题：优先尝试 packageManager.getLaunchIntentForPackage("com.miui.voiceassist")（或 ACTION_MAIN + CATEGORY_LAUNCHER + setPackage）打开超级小爱完整界面，其次回退 ACTION_VOICE_ASSIST + setPackage("com.miui.voiceassist")；并在 inject() 找不到 EditText 时，不仅尝试匹配键盘/输入按钮（包含 viewId 含 keyboard/input/text/edit 的按钮），还收集当前 com.miui.voiceassist 窗口内可见节点摘要（class/id/text/desc，最多 12 条）记录到 lastUiDump；3) 在 DeviceActionExecutor.testSuperXiaoAiBridge() / MainActivity 的测试弹窗中，若出现 xiaoai_input_not_found 或 xiaoai_send_button_not_found，通过弹窗显示诊断节点信息（支持一键复制），便于精准适配不同版本 HyperOS 超级小爱控件。
- **验收标准**：SuperXiaoAiBridgeService 中没有任何不带 setPackage("com.miui.voiceassist") 的辅助拉起 Intent，不会再弹出或打开 Google；优先使用 CATEGORY_LAUNCHER 拉起 com.miui.voiceassist 主界面，保留 ACTION_VOICE_ASSIST + setPackage 回退；找不到输入框或发送按钮时，能够生成可读的节点诊断摘要并在 MainActivity 测试结果弹窗展示（支持复制）；Android XML 解析通过
- **验证命令**：`python3 -c "import xml.etree.ElementTree as ET; ET.parse('android/app/src/main/AndroidManifest.xml'); print('XML_OK')"`
- **备注 / 驳回原因**：两阶段验收通过：仅修改4个允许文件，所有Intent已锁定com.miui.voiceassist并新增节点诊断复制弹窗，XML校验通过

### [x] T9 · 补全 com.miui.voiceassist 定向 ACTION_ASSIST 拉起与导出 Activity 诊断
- **目标**：T8 移除了无包名 ASSIST 后，由于只保留了 CATEGORY_LAUNCHER 和 VOICE_ASSIST+setPackage，导致 HyperOS 上报 xiaoai_launch_failed（无法打开超级小爱）。请修改 android/ 解决：1) 在 SuperXiaoAiBridgeService.launchSuperXiaoAi() 中优先尝试 Intent(Intent.ACTION_ASSIST).setPackage("com.miui.voiceassist") 与 Intent(Intent.ACTION_VOICE_COMMAND).setPackage("com.miui.voiceassist")，再尝试 getLaunchIntentForPackage("com.miui.voiceassist")、ACTION_VOICE_ASSIST.setPackage("com.miui.voiceassist")，以及通过 packageManager.getPackageInfo("com.miui.voiceassist", PackageManager.GET_ACTIVITIES) 动态发现的 exported=true 入口 Activity（排除 CTAAlertActivity/Settings 类页面优先）；2) 若所有拉起均失败，将 lastLaunchFailure 异常信息与包内 exported Activity 列表写入 lastUiDump；3) 在 DeviceActionExecutor 与 MainActivity 中，当结果为 xiaoai_launch_failed 时也弹出带「复制节点信息」的诊断弹窗（不仅限 input_not_found），方便用户直接复制异常与小爱导出组件列表。
- **验收标准**：launchSuperXiaoAi() 全部 Intent 仍严格限定到 com.miui.voiceassist（绝不拉起 Google），包含 ACTION_ASSIST.setPackage、ACTION_VOICE_COMMAND.setPackage 与动态 exported Activity 探测；发生 xiaoai_launch_failed 时记录详细异常与 com.miui.voiceassist 的 exported Activity 列表，并在 MainActivity 诊断弹窗展示与支持复制；修改仅限于 3 个指定文件且 Kotlin 语法编译检查通过
- **验证命令**：`python3 -c "import pathlib; s=pathlib.Path('android/app/src/main/java/com/jarvis/xiaomi/service/SuperXiaoAiBridgeService.kt').read_text(); assert 'ACTION_ASSIST' in s and 'GET_ACTIVITIES' in s; print('XIAOAI_BRIDGE_OK')"`
- **备注 / 驳回原因**：两阶段验收通过：仅修改3个允许文件，补全定向ASSIST、动态导出Activity探测与异常诊断复制弹窗
