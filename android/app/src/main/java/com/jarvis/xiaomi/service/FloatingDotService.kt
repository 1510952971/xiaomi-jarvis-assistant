package com.jarvis.xiaomi.service

import android.app.Service
import android.content.Intent
import android.graphics.PixelFormat
import android.os.Build
import android.os.IBinder
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import com.jarvis.xiaomi.R
import com.jarvis.xiaomi.data.JarvisApiClient
import com.jarvis.xiaomi.data.SettingsStore
import com.jarvis.xiaomi.ui.MainActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.abs

/**
 * Screen-edge floating Dot overlay for instant natural-language input from any app.
 */
class FloatingDotService : Service() {

    private lateinit var wm: WindowManager
    private lateinit var overlayView: View
    private lateinit var params: WindowManager.LayoutParams
    private lateinit var api: JarvisApiClient
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    override fun onCreate() {
        super.onCreate()
        isRunning = true
        api = JarvisApiClient(SettingsStore(this))
        wm = getSystemService(WINDOW_SERVICE) as WindowManager

        overlayView = LayoutInflater.from(this).inflate(R.layout.view_floating_dot, null)
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }

        params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            type,
            WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = 24
            y = 320
        }

        val orb = overlayView.findViewById<TextView>(R.id.tvDotOrb)
        val panel = overlayView.findViewById<View>(R.id.llDotPanel)
        val etPrompt = overlayView.findViewById<EditText>(R.id.etDotPrompt)
        val btnSend = overlayView.findViewById<Button>(R.id.btnDotSend)
        val btnOpenApp = overlayView.findViewById<Button>(R.id.btnDotOpenApp)

        setupDragAndTap(orb) {
            panel.visibility = if (panel.visibility == View.VISIBLE) View.GONE else View.VISIBLE
            params.flags = if (panel.visibility == View.VISIBLE) {
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
            } else {
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
            }
            wm.updateViewLayout(overlayView, params)
        }

        btnSend.setOnClickListener {
            val text = etPrompt.text.toString().trim()
            if (text.isBlank()) return@setOnClickListener
            scope.launch {
                val res = api.postEvent("chat", "floating_dot", "悬浮球指令", text)
                withContext(Dispatchers.Main) {
                    if (res.isSuccess) {
                        etPrompt.setText("")
                        panel.visibility = View.GONE
                        params.flags = WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        wm.updateViewLayout(overlayView, params)
                        Toast.makeText(this@FloatingDotService, "已交给管家处理", Toast.LENGTH_SHORT).show()
                    } else {
                        Toast.makeText(this@FloatingDotService, "发送失败：${res.exceptionOrNull()?.message}", Toast.LENGTH_SHORT).show()
                    }
                }
            }
        }

        btnOpenApp.setOnClickListener {
            startActivity(Intent(this, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            })
            panel.visibility = View.GONE
        }

        params.flags = WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
        wm.addView(overlayView, params)
    }

    private fun setupDragAndTap(target: View, onTap: () -> Unit) {
        var startX = 0
        var startY = 0
        var touchX = 0f
        var touchY = 0f
        target.setOnTouchListener { _, event ->
            when (event.action) {
                MotionEvent.ACTION_DOWN -> {
                    startX = params.x
                    startY = params.y
                    touchX = event.rawX
                    touchY = event.rawY
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    params.x = startX + (event.rawX - touchX).toInt()
                    params.y = startY + (event.rawY - touchY).toInt()
                    wm.updateViewLayout(overlayView, params)
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (abs(event.rawX - touchX) < 12 && abs(event.rawY - touchY) < 12) {
                        onTap()
                    }
                    true
                }
                else -> false
            }
        }
    }

    override fun onDestroy() {
        isRunning = false
        scope.cancel()
        runCatching { wm.removeView(overlayView) }
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        @Volatile
        var isRunning: Boolean = false
            private set
    }
}
