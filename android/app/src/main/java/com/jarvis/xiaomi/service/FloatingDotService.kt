package com.jarvis.xiaomi.service

import android.app.Service
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.Point
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.hardware.display.DisplayManager
import android.os.Build
import android.os.IBinder
import android.view.Display
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.inputmethod.InputMethodManager
import android.view.WindowInsets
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
import kotlin.math.ceil

/**
 * Screen-edge floating Dot overlay for instant natural-language input from any app.
 */
class FloatingDotService : Service() {

    private lateinit var wm: WindowManager
    private lateinit var overlayView: View
    private lateinit var params: WindowManager.LayoutParams
    private lateinit var orb: TextView
    private lateinit var panel: View
    private lateinit var etPrompt: EditText
    private lateinit var inputMethod: InputMethodManager
    private var expandedPanelWidth = 0
    private lateinit var api: JarvisApiClient
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    override fun onCreate() {
        super.onCreate()
        isRunning = true
        api = JarvisApiClient(SettingsStore(this))
        val overlayContext = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val display = getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY)
            createDisplayContext(display).createWindowContext(WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY, null)
        } else {
            this
        }
        wm = overlayContext.getSystemService(WindowManager::class.java)
        overlayView = LayoutInflater.from(overlayContext).inflate(R.layout.view_floating_dot, null)
        orb = overlayView.findViewById(R.id.tvDotOrb)
        panel = overlayView.findViewById(R.id.llDotPanel)
        etPrompt = overlayView.findViewById(R.id.etDotPrompt)
        inputMethod = overlayContext.getSystemService(InputMethodManager::class.java)
        expandedPanelWidth = panel.layoutParams.width
        orb.background = GradientDrawable().apply {
            shape = GradientDrawable.OVAL
            setColor(Color.parseColor("#CC2563EB"))
        }

        params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.LEFT
            x = dp(28)
            y = dp(160)
            softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
        }
        constrainHorizontalPosition()

        orb.setOnClickListener {
            if (panel.visibility == View.VISIBLE) collapsePanel() else expandPanel()
        }
        setupDragAndTap(orb)
        overlayView.setOnTouchListener { _, event ->
            if (event.actionMasked == MotionEvent.ACTION_OUTSIDE && panel.visibility == View.VISIBLE) {
                collapsePanel()
                true
            } else {
                false
            }
        }

        val btnSend = overlayView.findViewById<Button>(R.id.btnDotSend)
        val btnOpenApp = overlayView.findViewById<Button>(R.id.btnDotOpenApp)

        btnSend.setOnClickListener {
            val text = etPrompt.text.toString().trim()
            if (text.isBlank()) return@setOnClickListener
            scope.launch {
                val res = api.postEvent("chat", "floating_dot", "悬浮球指令", text)
                withContext(Dispatchers.Main) {
                    if (res.isSuccess) {
                        etPrompt.setText("")
                        collapsePanel()
                        Toast.makeText(this@FloatingDotService, "已交给管家处理", Toast.LENGTH_SHORT).show()
                    } else {
                        Toast.makeText(this@FloatingDotService, "发送失败：${res.exceptionOrNull()?.message}", Toast.LENGTH_SHORT).show()
                    }
                }
            }
        }

        btnOpenApp.setOnClickListener {
            collapsePanel()
            startActivity(Intent(this, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            })
        }

        wm.addView(overlayView, params)
        overlayView.viewTreeObserver.addOnWindowFocusChangeListener { hasFocus ->
            if (hasFocus && panel.visibility == View.VISIBLE) showKeyboard()
        }
    }

    private fun expandPanel() {
        panel.visibility = View.VISIBLE
        params.flags = WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
            WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH
        constrainHorizontalPosition()
        wm.updateViewLayout(overlayView, params)
        etPrompt.requestFocus()
        showKeyboard()
    }

    private fun showKeyboard() {
        etPrompt.post {
            if (panel.visibility == View.VISIBLE && etPrompt.hasWindowFocus()) {
                inputMethod.showSoftInput(etPrompt, InputMethodManager.SHOW_IMPLICIT)
            }
        }
    }

    private fun collapsePanel() {
        if (panel.visibility == View.VISIBLE) {
            inputMethod.hideSoftInputFromWindow(etPrompt.windowToken, 0)
            etPrompt.clearFocus()
        }
        panel.visibility = View.GONE
        params.flags = WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
        constrainHorizontalPosition()
        wm.updateViewLayout(overlayView, params)
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        constrainHorizontalPosition()
        wm.updateViewLayout(overlayView, params)
    }

    @Suppress("DEPRECATION")
    private fun constrainHorizontalPosition() {
        val width = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val metrics = wm.currentWindowMetrics
            val insets = metrics.windowInsets.getInsetsIgnoringVisibility(
                WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout()
            )
            metrics.bounds.width() - insets.left - insets.right
        } else {
            Point().also { wm.defaultDisplay.getSize(it) }.x
        }
        val margin = dp(28)
        val orbWidth = dp(44)
        val available = (width - 2 * margin).coerceAtLeast(orbWidth)
        val panelWidth = minOf(expandedPanelWidth, available)
        if (panel.layoutParams.width != panelWidth) {
            panel.layoutParams = panel.layoutParams.apply { this.width = panelWidth }
        }
        val overlayWidth = if (panel.visibility == View.VISIBLE) maxOf(orbWidth, panelWidth) else orbWidth
        params.x = params.x.coerceIn(margin, (width - overlayWidth - margin).coerceAtLeast(margin))
    }

    private fun dp(value: Int): Int = ceil(value * orb.resources.displayMetrics.density).toInt()

    private fun setupDragAndTap(target: View) {
        val touchSlop = ViewConfiguration.get(this).scaledTouchSlop
        var startX = 0
        var startY = 0
        var touchX = 0f
        var touchY = 0f
        var dragging = false
        target.setOnTouchListener { _, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    startX = params.x
                    startY = params.y
                    touchX = event.rawX
                    touchY = event.rawY
                    dragging = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = event.rawX - touchX
                    val dy = event.rawY - touchY
                    if (dragging || abs(dx) >= touchSlop || abs(dy) >= touchSlop) {
                        dragging = true
                        params.x = startX + dx.toInt()
                        params.y = startY + dy.toInt()
                        constrainHorizontalPosition()
                        wm.updateViewLayout(overlayView, params)
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    constrainHorizontalPosition()
                    wm.updateViewLayout(overlayView, params)
                    if (!dragging) target.performClick()
                    true
                }
                MotionEvent.ACTION_CANCEL -> {
                    constrainHorizontalPosition()
                    wm.updateViewLayout(overlayView, params)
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
