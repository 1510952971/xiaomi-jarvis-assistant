package com.jarvis.xiaomi.ui

import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.widget.Toast
import com.jarvis.xiaomi.data.DeviceAction
import com.jarvis.xiaomi.data.JarvisApiClient
import com.jarvis.xiaomi.data.SettingsStore
import com.jarvis.xiaomi.executor.DeviceActionExecutor
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class PlanApprovalReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ACTION_CHOOSE_OPTION) return
        val taskId = intent.getStringExtra(EXTRA_TASK_ID) ?: return
        val optionId = intent.getStringExtra(EXTRA_OPTION_ID) ?: return
        val notifId = intent.getIntExtra(EXTRA_NOTIFICATION_ID, 0)

        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (notifId != 0) nm.cancel(notifId)

        val pendingResult = goAsync()
        val api = JarvisApiClient(SettingsStore(context))
        val executor = DeviceActionExecutor(context)

        CoroutineScope(Dispatchers.IO).launch {
            try {
                val res = api.chooseOption(taskId, optionId)
                res.onSuccess { json ->
                    val arr = json.optJSONArray("dispatched_actions")
                    if (arr != null) {
                        for (i in 0 until arr.length()) {
                            val act = DeviceAction.fromJson(arr.getJSONObject(i))
                            val (status, msg) = executor.execute(act)
                            api.ackAction(act.id, status, msg)
                        }
                    }
                    withContext(Dispatchers.Main) {
                        Toast.makeText(context, "方案已确认并安排闹钟与提醒", Toast.LENGTH_SHORT).show()
                    }
                }.onFailure { err ->
                    withContext(Dispatchers.Main) {
                        Toast.makeText(context, "确认失败：${err.message}", Toast.LENGTH_SHORT).show()
                    }
                }
            } finally {
                pendingResult.finish()
            }
        }
    }

    companion object {
        const val ACTION_CHOOSE_OPTION = "com.jarvis.xiaomi.CHOOSE_OPTION"
        const val EXTRA_TASK_ID = "task_id"
        const val EXTRA_OPTION_ID = "option_id"
        const val EXTRA_NOTIFICATION_ID = "notification_id"
    }
}
