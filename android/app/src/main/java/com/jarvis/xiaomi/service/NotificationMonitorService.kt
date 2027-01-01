package com.jarvis.xiaomi.service

import android.app.Notification
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import com.jarvis.xiaomi.data.JarvisApiClient
import com.jarvis.xiaomi.data.SettingsStore
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import java.util.concurrent.ConcurrentHashMap

class NotificationMonitorService : NotificationListenerService() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private lateinit var settings: SettingsStore
    private lateinit var api: JarvisApiClient
    private val recentFingerprints = ConcurrentHashMap<String, Long>()

    override fun onCreate() {
        super.onCreate()
        settings = SettingsStore(this)
        api = JarvisApiClient(settings)
    }

    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        if (sbn == null || sbn.packageName == packageName) return
        val extras = sbn.notification?.extras ?: return
        val title = extras.getCharSequence(Notification.EXTRA_TITLE)?.toString()?.trim().orEmpty()
        val text = (extras.getCharSequence(Notification.EXTRA_BIG_TEXT)
            ?: extras.getCharSequence(Notification.EXTRA_TEXT))?.toString()?.trim().orEmpty()
        if (title.isBlank() && text.isBlank()) return

        val combined = "$title $text"
        val allowedByPkg = sbn.packageName in settings.getPackageWhitelist()
        val allowedByKw = settings.getKeywordWhitelist().any { combined.contains(it) }
        if (!allowedByPkg && !allowedByKw) return

        val fp = "${sbn.packageName}|$title|$text"
        val now = System.currentTimeMillis()
        val prev = recentFingerprints[fp]
        if (prev != null && now - prev < 5 * 60 * 1000L) return
        recentFingerprints[fp] = now

        scope.launch {
            api.postEvent(
                type = "notification",
                source = sbn.packageName,
                title = title,
                text = text,
            )
        }
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }
}
