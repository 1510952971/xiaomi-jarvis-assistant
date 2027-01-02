package com.jarvis.xiaomi.executor

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.provider.AlarmClock
import androidx.core.app.NotificationCompat
import com.jarvis.xiaomi.data.DeviceAction
import com.jarvis.xiaomi.data.PlanOption
import com.jarvis.xiaomi.service.SuperXiaoAiBridgeService
import com.jarvis.xiaomi.ui.MainActivity
import com.jarvis.xiaomi.ui.PlanApprovalReceiver
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

class DeviceActionExecutor(private val context: Context) {

    data class XiaoAiResult(val status: String, val code: String, val uiDump: String? = null)

    private val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

    init {
        ensureChannels()
    }

    suspend fun execute(action: DeviceAction): Pair<String, String> = when (action.actionType) {
        "SHOW_PLAN_NOTIFICATION" -> showPlanNotification(action)
        "SET_ALARM" -> setXiaomiAlarm(action)
        "SHOW_REMINDER" -> showReminderNotification(action)
        "CALL_SUPER_XIAOAI" -> delegateToSuperXiaoAi(action)
        else -> "failed" to "unsupported_action:${action.actionType}"
    }

    private fun showPlanNotification(action: DeviceAction): Pair<String, String> {
        val taskId = action.payload.optString("task_id")
        val title = action.payload.optString("title", "新任务方案待确认")
        val summary = action.payload.optString("summary")
        val options = PlanOption.listFromJson(action.payload.optJSONArray("options"))

        val openIntent = PendingIntent.getActivity(
            context,
            taskId.hashCode(),
            Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val builder = NotificationCompat.Builder(context, CHANNEL_APPROVAL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(title)
            .setContentText(summary)
            .setStyle(NotificationCompat.BigTextStyle().bigText(summary))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(openIntent)

        val notifId = taskId.hashCode()
        options.take(3).forEachIndexed { idx, opt ->
            val chooseIntent = Intent(context, PlanApprovalReceiver::class.java).apply {
                this.action = PlanApprovalReceiver.ACTION_CHOOSE_OPTION
                putExtra(PlanApprovalReceiver.EXTRA_TASK_ID, taskId)
                putExtra(PlanApprovalReceiver.EXTRA_OPTION_ID, opt.id)
                putExtra(PlanApprovalReceiver.EXTRA_NOTIFICATION_ID, notifId)
            }
            val pi = PendingIntent.getBroadcast(
                context,
                (taskId + opt.id).hashCode() + idx,
                chooseIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            builder.addAction(0, "选${opt.mode}", pi)
        }

        nm.notify(notifId, builder.build())
        return "acked" to "plan_notification_shown"
    }

    private fun setXiaomiAlarm(action: DeviceAction): Pair<String, String> {
        val hour = action.payload.optInt("hour", 8)
        val minute = action.payload.optInt("minute", 0)
        val message = action.payload.optString("message", "Jarvis 出行提醒")
        val skipUi = action.payload.optBoolean("skip_ui", false)

        val intent = Intent(AlarmClock.ACTION_SET_ALARM).apply {
            putExtra(AlarmClock.EXTRA_HOUR, hour)
            putExtra(AlarmClock.EXTRA_MINUTES, minute)
            putExtra(AlarmClock.EXTRA_MESSAGE, message)
            putExtra(AlarmClock.EXTRA_SKIP_UI, skipUi)
            flags = Intent.FLAG_ACTIVITY_NEW_TASK
        }
        return runCatching {
            context.startActivity(intent)
            "acked" to "alarm_intent_launched:${"%02d:%02d".format(hour, minute)}"
        }.getOrElse { err ->
            showReminderNotification(
                DeviceAction(
                    id = action.id,
                    taskId = action.taskId,
                    actionType = "SHOW_REMINDER",
                    payload = action.payload.put("title", "请确认闹钟 ${"%02d:%02d".format(hour, minute)}"),
                    status = "pending",
                )
            )
            "failed" to (err.message ?: "alarm_intent_failed")
        }
    }

    private fun showReminderNotification(action: DeviceAction): Pair<String, String> {
        val title = action.payload.optString("title", "Jarvis 提醒")
        val message = action.payload.optString("message")
        val urgent = action.payload.optString("urgency") == "high"
        val channel = if (urgent) CHANNEL_URGENT else CHANNEL_APPROVAL

        val builder = NotificationCompat.Builder(context, channel)
            .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
            .setContentTitle(title)
            .setContentText(message)
            .setStyle(NotificationCompat.BigTextStyle().bigText(message))
            .setPriority(if (urgent) NotificationCompat.PRIORITY_MAX else NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)

        nm.notify(action.id.hashCode(), builder.build())
        return "acked" to "reminder_shown"
    }

    private suspend fun delegateToSuperXiaoAi(action: DeviceAction): Pair<String, String> {
        val command = action.payload.optString("command")
        if (command.isBlank()) return "failed" to "empty_command"

        val result = awaitXiaoAi(command, action.id)
        if (result.code == "accessibility_not_enabled") {
            showReminderNotification(
                DeviceAction(
                    id = action.id,
                    taskId = action.taskId,
                    actionType = "SHOW_REMINDER",
                    payload = org.json.JSONObject()
                        .put("title", "需要开启无障碍权限以调用超级小爱")
                        .put("message", "待执行指令：$command")
                        .put("urgency", "high"),
                    status = "pending",
                )
            )
        }
        return result.status to result.code
    }

    suspend fun testSuperXiaoAiBridge(): XiaoAiResult =
        awaitXiaoAi("你好，请介绍一下自己")

    private suspend fun awaitXiaoAi(command: String, actionId: String? = null): XiaoAiResult =
        withContext(Dispatchers.Main.immediate) {
            val bridge = SuperXiaoAiBridgeService.instance
                ?: return@withContext XiaoAiResult("failed", "accessibility_not_enabled")
            val response = CompletableDeferred<XiaoAiResult>()
            val callback: (SuperXiaoAiBridgeService.CommandResult) -> Unit = { result ->
                val hasDiagnostic = result == SuperXiaoAiBridgeService.CommandResult.LAUNCH_FAILED ||
                    result == SuperXiaoAiBridgeService.CommandResult.INPUT_NOT_FOUND ||
                    result == SuperXiaoAiBridgeService.CommandResult.SEND_NOT_FOUND
                val uiDump = if (actionId == null && hasDiagnostic) bridge.lastUiDump else null
                val status = if (result == SuperXiaoAiBridgeService.CommandResult.SENT) "acked" else "failed"
                response.complete(XiaoAiResult(status, result.code, uiDump))
            }
            try {
                withTimeoutOrNull(XIAOAI_TIMEOUT_MS) {
                    bridge.executeCommand(command, actionId, callback)
                    response.await()
                } ?: XiaoAiResult("failed", "xiaoai_bridge_timeout")
            } finally {
                bridge.stopWaiting(callback)
            }
        }

    private fun ensureChannels() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val channels = listOf(
            NotificationChannel(CHANNEL_APPROVAL, "方案审批与规划", NotificationManager.IMPORTANCE_HIGH),
            NotificationChannel(CHANNEL_URGENT, "到点出行强提醒", NotificationManager.IMPORTANCE_HIGH).apply {
                enableVibration(true)
            },
        )
        channels.forEach { nm.createNotificationChannel(it) }
    }

    companion object {
        private const val XIAOAI_TIMEOUT_MS = 6_000L
        const val CHANNEL_APPROVAL = "jarvis_approval"
        const val CHANNEL_URGENT = "jarvis_urgent"
    }
}
