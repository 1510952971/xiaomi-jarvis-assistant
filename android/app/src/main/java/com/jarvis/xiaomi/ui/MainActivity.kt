package com.jarvis.xiaomi.ui

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ClipDescription
import android.content.ClipboardManager
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PersistableBundle
import android.provider.Settings
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.recyclerview.widget.LinearLayoutManager
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.jarvis.xiaomi.data.DeviceAction
import com.jarvis.xiaomi.data.JarvisApiClient
import com.jarvis.xiaomi.data.SettingsStore
import com.jarvis.xiaomi.databinding.ActivityMainBinding
import com.jarvis.xiaomi.executor.DeviceActionExecutor
import com.jarvis.xiaomi.service.FloatingDotService
import com.jarvis.xiaomi.service.JarvisForegroundService
import com.jarvis.xiaomi.service.NotificationMonitorService
import com.jarvis.xiaomi.service.SuperXiaoAiBridgeService
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var settings: SettingsStore
    private lateinit var api: JarvisApiClient
    private lateinit var executor: DeviceActionExecutor
    private lateinit var adapter: TaskAdapter
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        settings = SettingsStore(this)
        api = JarvisApiClient(settings)
        executor = DeviceActionExecutor(this)

        binding.etServerUrl.setText(settings.serverUrl)
        binding.etApiToken.setText(settings.apiToken)

        adapter = TaskAdapter { taskId, optionId -> chooseOption(taskId, optionId) }
        binding.rvTasks.layoutManager = LinearLayoutManager(this)
        binding.rvTasks.adapter = adapter

        requestNotificationPermissionIfNeeded()
        setupListeners()
        startForegroundServiceCompat()
    }

    override fun onResume() {
        super.onResume()
        refreshPermissionSummary()
        refreshTasks()
    }

    private fun setupListeners() {
        binding.btnSaveConnect.setOnClickListener {
            settings.serverUrl = binding.etServerUrl.text.toString()
            settings.apiToken = binding.etApiToken.text.toString()
            startForegroundServiceCompat(reconnect = true)
            refreshTasks()
            Toast.makeText(this, "配置已保存并尝试重连", Toast.LENGTH_SHORT).show()
        }

        binding.btnToggleDot.setOnClickListener {
            if (!Settings.canDrawOverlays(this)) {
                startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
                return@setOnClickListener
            }
            val dotIntent = Intent(this, FloatingDotService::class.java)
            if (FloatingDotService.isRunning) {
                stopService(dotIntent)
                binding.btnToggleDot.text = "开启悬浮球"
            } else {
                startService(dotIntent)
                binding.btnToggleDot.text = "关闭悬浮球"
            }
        }

        binding.btnPermNotif.setOnClickListener {
            startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
        }
        binding.btnPermAccess.setOnClickListener {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }
        binding.btnPermOverlay.setOnClickListener {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
        }

        binding.btnTestXiaoAi.setOnClickListener { testXiaoAiBridge() }
        binding.btnBackgroundSettings.setOnClickListener { showBackgroundSettings() }

        binding.btnSendQuick.setOnClickListener {
            val text = binding.etQuickInput.text.toString().trim()
            if (text.isBlank()) return@setOnClickListener
            sendEvent("chat", "android_app", "手动吩咐", text)
            binding.etQuickInput.setText("")
        }

        binding.btnSimulateTicket.setOnClickListener {
            sendEvent(
                type = "notification",
                source = "com.MobileTicket",
                title = "铁路12306出票通知",
                text = "购票成功！G123次，明天 14:30 由上海虹桥站开往北京南。",
            )
        }

        binding.btnRefreshTasks.setOnClickListener { refreshTasks() }
    }

    private fun testXiaoAiBridge() {
        binding.btnTestXiaoAi.isEnabled = false
        scope.launch {
            try {
                val (status, result, uiDump) = executor.testSuperXiaoAiBridge()
                val message = if (status == "acked") {
                    "测试指令已通过超级小爱界面发送，请查看小爱回复。"
                } else {
                    when (result) {
                        "accessibility_not_enabled" -> "请先在「无障碍(小爱)」中启用桥接服务。"
                        "xiaoai_bridge_busy" -> "桥接正在执行另一条指令，请稍后再试。"
                        "xiaoai_bridge_timeout" -> "等待桥接回执超时。"
                        "xiaoai_launch_failed" -> "无法打开超级小爱。"
                        "xiaoai_window_unavailable" -> "未检测到超级小爱窗口，请解锁手机后重试。"
                        "xiaoai_input_not_found" -> "未找到超级小爱的文字输入框。"
                        "xiaoai_input_rejected" -> "超级小爱拒绝写入输入框。"
                        "xiaoai_input_changed" -> "输入框内容发生变化，测试指令未发送。"
                        "xiaoai_send_button_not_found" -> "未找到可用的发送按钮。"
                        "xiaoai_send_click_rejected" -> "超级小爱拒绝了发送操作。"
                        "xiaoai_bridge_disconnected" -> "无障碍桥接已断开。"
                        "xiaoai_bridge_interrupted" -> "无障碍桥接被系统中断。"
                        else -> "桥接测试失败（$result）。"
                    }
                }
                if (result == "xiaoai_launch_failed" || result == "xiaoai_input_not_found" ||
                    result == "xiaoai_send_button_not_found"
                ) {
                    showXiaoAiDiagnostics(message, uiDump)
                } else {
                    Toast.makeText(this@MainActivity, message, Toast.LENGTH_LONG).show()
                }
            } finally {
                binding.btnTestXiaoAi.isEnabled = true
            }
        }
    }

    private fun showXiaoAiDiagnostics(message: String, uiDump: String?) {
        val dialog = MaterialAlertDialogBuilder(this)
            .setTitle("超级小爱桥接诊断")
            .setMessage("$message\n\n${uiDump ?: "没有可用的诊断信息。"}")
            .setNegativeButton("关闭", null)
        if (uiDump != null) {
            dialog.setNeutralButton("复制节点信息") { _, _ ->
                val clip = ClipData.newPlainText("超级小爱节点诊断", uiDump)
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    clip.description.extras = PersistableBundle().apply {
                        putBoolean(ClipDescription.EXTRA_IS_SENSITIVE, true)
                    }
                }
                getSystemService(ClipboardManager::class.java).setPrimaryClip(clip)
                Toast.makeText(this, "已复制节点信息", Toast.LENGTH_SHORT).show()
            }
        }
        dialog.show()
    }

    private fun showBackgroundSettings() {
        MaterialAlertDialogBuilder(this)
            .setTitle("自启动 / 省电策略")
            .setMessage(
                "为 Jarvis 开启「后台自启动」，并将「省电策略」设为「无限制」。" +
                    "\n\n若超级小爱无法从后台打开，进入「权限管理 → 其他权限」，允许「后台弹出界面」。部分机型显示为「后台弹出窗口」。",
            )
            .setPositiveButton("打开应用信息") { _, _ ->
                openBackgroundSettings(Settings.ACTION_APPLICATION_DETAILS_SETTINGS)
            }
            .setNeutralButton("后台弹出界面权限") { _, _ -> openXiaomiPermissions() }
            .setNegativeButton("电池设置") { _, _ ->
                openBackgroundSettings(Settings.ACTION_BATTERY_SAVER_SETTINGS)
            }
            .show()
    }

    private fun openXiaomiPermissions() {
        val intent = Intent("miui.intent.action.APP_PERM_EDITOR")
            .setPackage("com.miui.securitycenter")
            .putExtra("extra_pkgname", packageName)
        try {
            startActivity(intent)
        } catch (_: ActivityNotFoundException) {
            openBackgroundSettings(Settings.ACTION_APPLICATION_DETAILS_SETTINGS)
        } catch (_: SecurityException) {
            openBackgroundSettings(Settings.ACTION_APPLICATION_DETAILS_SETTINGS)
        }
    }

    private fun openBackgroundSettings(action: String) {
        val intent = Intent(action)
        if (action == Settings.ACTION_APPLICATION_DETAILS_SETTINGS) {
            intent.data = Uri.parse("package:$packageName")
        }
        try {
            startActivity(intent)
        } catch (_: ActivityNotFoundException) {
            Toast.makeText(this, "请在系统设置中搜索对应选项。", Toast.LENGTH_LONG).show()
        }
    }

    private fun sendEvent(type: String, source: String, title: String, text: String) {
        scope.launch {
            val res = withContext(Dispatchers.IO) { api.postEvent(type, source, title, text) }
            res.onSuccess {
                Toast.makeText(this@MainActivity, it.optString("summary", "已处理"), Toast.LENGTH_SHORT).show()
                refreshTasks()
            }.onFailure {
                Toast.makeText(this@MainActivity, "请求失败：${it.message}", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun chooseOption(taskId: String, optionId: String) {
        scope.launch {
            val res = withContext(Dispatchers.IO) { api.chooseOption(taskId, optionId) }
            res.onSuccess { json ->
                val arr = json.optJSONArray("dispatched_actions")
                if (arr != null) {
                    withContext(Dispatchers.IO) {
                        for (i in 0 until arr.length()) {
                            val act = DeviceAction.fromJson(arr.getJSONObject(i))
                            val (status, msg) = executor.execute(act)
                            api.ackAction(act.id, status, msg)
                        }
                    }
                }
                Toast.makeText(this@MainActivity, "已确认方案并触发执行", Toast.LENGTH_SHORT).show()
                refreshTasks()
            }.onFailure {
                Toast.makeText(this@MainActivity, "确认失败：${it.message}", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun refreshTasks() {
        val wsState = if (JarvisForegroundService.isConnected) "WebSocket 已连接" else "待连接 / 轮询模式"
        binding.tvConnectionStatus.text = "状态：$wsState (${settings.serverUrl})"

        scope.launch {
            val res = withContext(Dispatchers.IO) { api.fetchTasks() }
            res.onSuccess { tasks -> adapter.submitList(tasks) }
        }
    }

    private fun refreshPermissionSummary() {
        val notifOk = NotificationManagerCompat.getEnabledListenerPackages(this).contains(packageName) ||
            isNotificationListenerEnabled()
        val accessOk = SuperXiaoAiBridgeService.instance != null
        val overlayOk = Settings.canDrawOverlays(this)
        binding.tvPermSummary.text =
            "通知监听:${if (notifOk) "已开" else "未开"} | 无障碍(超级小爱):${if (accessOk) "已开" else "未开"} | 悬浮窗:${if (overlayOk) "已开" else "未开"}"
        binding.btnToggleDot.text = if (FloatingDotService.isRunning) "关闭悬浮球" else "开启悬浮球"
    }

    private fun isNotificationListenerEnabled(): Boolean {
        val flat = Settings.Secure.getString(contentResolver, "enabled_notification_listeners").orEmpty()
        return flat.contains(ComponentName(this, NotificationMonitorService::class.java).flattenToString())
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED
            ) {
                ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 101)
            }
        }
    }

    private fun startForegroundServiceCompat(reconnect: Boolean = false) {
        val intent = Intent(this, JarvisForegroundService::class.java).apply {
            if (reconnect) action = JarvisForegroundService.ACTION_RECONNECT
        }
        ContextCompat.startForegroundService(this, intent)
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }
}
