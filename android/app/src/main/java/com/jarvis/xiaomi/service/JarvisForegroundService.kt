package com.jarvis.xiaomi.service

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import com.jarvis.xiaomi.data.DeviceAction
import com.jarvis.xiaomi.data.JarvisApiClient
import com.jarvis.xiaomi.data.SettingsStore
import com.jarvis.xiaomi.executor.DeviceActionExecutor
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject

class JarvisForegroundService : Service() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private lateinit var api: JarvisApiClient
    private lateinit var executor: DeviceActionExecutor
    private var webSocket: WebSocket? = null
    private var stopped = false

    override fun onCreate() {
        super.onCreate()
        api = JarvisApiClient(SettingsStore(this))
        executor = DeviceActionExecutor(this)
        startForegroundNotification()
        connectSocket()
        startFallbackPoll()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_RECONNECT) {
            webSocket?.cancel()
            connectSocket()
        }
        return START_STICKY
    }

    private fun startForegroundNotification() {
        val nm = getSystemService(NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(CHANNEL_FG, "Jarvis 后台连接", NotificationManager.IMPORTANCE_LOW)
            nm.createNotificationChannel(ch)
        }
        val notif = NotificationCompat.Builder(this, CHANNEL_FG)
            .setSmallIcon(android.R.drawable.ic_menu_compass)
            .setContentTitle("Jarvis 管家在线")
            .setContentText("正在接收出行方案与定时提醒")
            .setOngoing(true)
            .build()
        startForeground(1001, notif)
    }

    private fun connectSocket() {
        if (stopped) return
        webSocket = api.openWebSocket(object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                isConnected = true
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                val msg = runCatching { JSONObject(text) }.getOrNull() ?: return
                if (msg.optString("type") == "device_action") {
                    val action = DeviceAction.fromJson(msg.getJSONObject("action"))
                    handleAction(action)
                }
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                isConnected = false
                scheduleReconnect()
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                isConnected = false
                scheduleReconnect()
            }
        })
    }

    private fun scheduleReconnect() {
        if (stopped) return
        scope.launch {
            delay(5000L)
            connectSocket()
        }
    }

    private fun startFallbackPoll() {
        scope.launch {
            while (!stopped) {
                if (!isConnected) {
                    api.fetchPendingActions().getOrNull()?.forEach { handleAction(it) }
                }
                delay(20_000L)
            }
        }
    }

    private fun handleAction(action: DeviceAction) {
        scope.launch {
            val (status, result) = executor.execute(action)
            api.ackAction(action.id, status, result)
        }
    }

    override fun onDestroy() {
        stopped = true
        isConnected = false
        webSocket?.close(1000, "service_stopped")
        scope.cancel()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        const val ACTION_RECONNECT = "com.jarvis.xiaomi.RECONNECT"
        private const val CHANNEL_FG = "jarvis_foreground"

        @Volatile
        var isConnected: Boolean = false
            private set
    }
}
