package com.jarvis.xiaomi.service

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.util.LruCache
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import androidx.annotation.MainThread

class SuperXiaoAiBridgeService : AccessibilityService() {

    enum class CommandResult(val code: String) {
        SENT("xiaoai_command_sent"),
        BUSY("xiaoai_bridge_busy"),
        DISCONNECTED("xiaoai_bridge_disconnected"),
        INTERRUPTED("xiaoai_bridge_interrupted"),
        LAUNCH_FAILED("xiaoai_launch_failed"),
        WINDOW_UNAVAILABLE("xiaoai_window_unavailable"),
        INPUT_NOT_FOUND("xiaoai_input_not_found"),
        INPUT_REJECTED("xiaoai_input_rejected"),
        INPUT_CHANGED("xiaoai_input_changed"),
        SEND_NOT_FOUND("xiaoai_send_button_not_found"),
        SEND_REJECTED("xiaoai_send_click_rejected"),
        BRIDGE_ERROR("xiaoai_bridge_error"),
    }

    private class Command(
        val text: String,
        val actionId: String?,
        callback: (CommandResult) -> Unit,
    ) {
        val callbacks = mutableSetOf(callback)
        var launchCandidates: Iterator<Intent>? = null
        var exportedActivities: List<ActivityInfo> = emptyList()
        var activityQueryFailure: Exception? = null
        var lastFailedIntent: String? = null
        var keyboardToggleClicked = false
        var lastLaunchFailure: RuntimeException? = null
    }

    // The active command, its callbacks and all window operations live on the main looper.
    private val mainHandler = Handler(Looper.getMainLooper())
    private val completedActions = LruCache<String, CommandResult>(64)
    private var active: Command? = null

    var lastUiDump: String? = null
        private set

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) = Unit

    override fun onInterrupt() {
        active?.let { finish(it, CommandResult.INTERRUPTED) }
    }

    override fun onUnbind(intent: Intent?): Boolean {
        disconnect()
        return super.onUnbind(intent)
    }

    override fun onDestroy() {
        disconnect()
        super.onDestroy()
    }

    @MainThread
    fun executeCommand(command: String, actionId: String?, callback: (CommandResult) -> Unit) {
        if (instance !== this) {
            callback(CommandResult.DISCONNECTED)
            return
        }
        actionId?.let { completedActions.get(it) }?.let {
            callback(it)
            return
        }
        val running = active
        if (running != null) {
            if (actionId != null && running.actionId == actionId) {
                running.callbacks += callback
            } else {
                callback(CommandResult.BUSY)
            }
            return
        }

        val request = Command(command, actionId, callback)
        active = request
        lastUiDump = null
        try {
            if (launchSuperXiaoAi(request)) {
                schedule(request, 650L) { inject(request, FALLBACK_RETRIES) }
            } else {
                finish(request, CommandResult.LAUNCH_FAILED)
            }
        } catch (error: RuntimeException) {
            reportError(request, error)
        }
    }

    @MainThread
    fun stopWaiting(callback: (CommandResult) -> Unit) {
        val request = active ?: return
        if (request.callbacks.remove(callback) && request.callbacks.isEmpty()) {
            active = null
            mainHandler.removeCallbacksAndMessages(request)
        }
    }

    private fun disconnect() {
        if (instance === this) instance = null
        active?.let { finish(it, CommandResult.DISCONNECTED) }
    }

    private fun finish(request: Command, result: CommandResult) {
        if (active !== request) return
        active = null
        mainHandler.removeCallbacksAndMessages(request)
        request.actionId?.let { completedActions.put(it, result) }
        request.callbacks.forEach { it(result) }
    }

    private fun schedule(request: Command, delayMillis: Long, step: () -> Unit) {
        mainHandler.postAtTime({
            if (active === request) {
                try {
                    step()
                } catch (error: RuntimeException) {
                    reportError(request, error)
                }
            }
        }, request, SystemClock.uptimeMillis() + delayMillis)
    }

    private fun reportError(request: Command, error: RuntimeException) {
        Log.w(TAG, "Super XiaoAI bridge operation failed", error)
        finish(request, CommandResult.BRIDGE_ERROR)
    }

    private fun launchSuperXiaoAi(request: Command): Boolean {
        val candidates = request.launchCandidates ?: xiaoAiLaunchCandidates(request).iterator().also {
            request.launchCandidates = it
        }
        while (candidates.hasNext()) {
            val intent = candidates.next().setPackage(XIAOAI_PACKAGE).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            try {
                startActivity(intent)
                request.keyboardToggleClicked = false
                return true
            } catch (error: RuntimeException) {
                request.lastFailedIntent = intent.component?.flattenToShortString() ?: intent.action
                request.lastLaunchFailure = error
            }
        }
        lastUiDump = summarizeLaunchFailure(request)
        Log.w(TAG, "No launch attempt opened a usable Super XiaoAI window", request.lastLaunchFailure)
        return false
    }

    private fun xiaoAiLaunchCandidates(request: Command): Sequence<Intent> = sequence {
        yield(Intent(Intent.ACTION_ASSIST).setPackage(XIAOAI_PACKAGE))
        yield(Intent(Intent.ACTION_VOICE_COMMAND).setPackage(XIAOAI_PACKAGE))
        val launcher = try {
            packageManager.getLaunchIntentForPackage(XIAOAI_PACKAGE)
        } catch (error: RuntimeException) {
            request.lastFailedIntent = "getLaunchIntentForPackage"
            request.lastLaunchFailure = error
            null
        }
        if (launcher != null && (launcher.component == null || launcher.component?.packageName == XIAOAI_PACKAGE)) {
            yield(launcher.setPackage(XIAOAI_PACKAGE))
        }
        yield(Intent(ACTION_VOICE_ASSIST).setPackage(XIAOAI_PACKAGE))

        request.exportedActivities = try {
            findExportedActivities()
        } catch (error: PackageManager.NameNotFoundException) {
            request.activityQueryFailure = error
            emptyList()
        } catch (error: RuntimeException) {
            request.activityQueryFailure = error
            emptyList()
        }
        val entryPoints = request.exportedActivities
            .filter { activity ->
                val name = activity.name.substringAfterLast('.')
                activity.enabled &&
                    !name.contains("CTAAlert", ignoreCase = true) &&
                    !name.contains("Settings", ignoreCase = true) &&
                    !name.contains("SettingActivity", ignoreCase = true)
            }
            .sortedByDescending { activity ->
                val name = activity.name.substringAfterLast('.')
                ENTRY_POINT_NAMES.any { name.contains(it, ignoreCase = true) }
            }
        for (activity in entryPoints) {
            yield(Intent(Intent.ACTION_MAIN).setClassName(XIAOAI_PACKAGE, activity.name).setPackage(XIAOAI_PACKAGE))
        }
    }

    @Suppress("DEPRECATION")
    private fun findExportedActivities(): List<ActivityInfo> =
        packageManager.getPackageInfo(XIAOAI_PACKAGE, PackageManager.GET_ACTIVITIES)
            .activities.orEmpty()
            .filter { it.exported && it.packageName == XIAOAI_PACKAGE }
            .sortedBy { it.name }

    private fun summarizeLaunchFailure(request: Command): String = buildString {
        appendLine("无法打开 $XIAOAI_PACKAGE")
        val failure = request.lastLaunchFailure
        if (failure != null) {
            appendLine("最后一次启动异常（${request.lastFailedIntent}）：$failure")
        } else {
            appendLine("系统接受了启动请求，但未出现可用的小爱窗口。")
        }
        appendLine()
        appendLine("包内导出 Activity（${request.exportedActivities.size}）：")
        val queryFailure = request.activityQueryFailure
        if (queryFailure != null) {
            appendLine("读取失败：$queryFailure")
        } else if (request.exportedActivities.isEmpty()) {
            appendLine("未发现导出 Activity。")
        } else {
            request.exportedActivities.forEach { appendLine(it.name) }
        }
    }.trimEnd()

    private fun inject(request: Command, retries: Int) {
        val result = withXiaoAiRoot { root ->
            val entered = withMatchingNode(root, { it.isEditable && it.isVisibleToUser }) { input ->
                val args = Bundle().apply {
                    putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, request.text)
                }
                input.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
                input.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
            }
            when (entered) {
                true -> null
                false -> CommandResult.INPUT_REJECTED
                null -> {
                    if (retries == 0) {
                        lastUiDump = summarizeVisibleNodes(root)
                    } else if (!request.keyboardToggleClicked) {
                        val click: (AccessibilityNodeInfo) -> Boolean = {
                            it.performAction(AccessibilityNodeInfo.ACTION_CLICK)
                        }
                        val labeledToggle = withMatchingNode(root, { hasControlLabel(it, KEYBOARD_LABELS) }, click)
                        request.keyboardToggleClicked = labeledToggle == true ||
                            withMatchingNode(root, ::isKeyboardToggleById, click) == true
                    }
                    CommandResult.INPUT_NOT_FOUND
                }
            }
        }

        if (result == null) {
            schedule(request, 250L) { send(request, SEND_RETRIES) }
        } else if (retries > 0) {
            schedule(request, RETRY_DELAY_MS) { inject(request, retries - 1) }
        } else if (result == CommandResult.WINDOW_UNAVAILABLE) {
            // Android can accept the intent without displaying a XiaoAI window.
            if (launchSuperXiaoAi(request)) {
                schedule(request, 350L) { inject(request, FALLBACK_RETRIES) }
            } else {
                finish(request, CommandResult.LAUNCH_FAILED)
            }
        } else {
            finish(request, result)
        }
    }

    private fun send(request: Command, retries: Int) {
        val result = withXiaoAiRoot { root ->
            val inputMatches = withMatchingNode(root, { it.isEditable && it.isVisibleToUser }) {
                it.text?.toString() == request.text
            }
            if (inputMatches != true) {
                return@withXiaoAiRoot if (inputMatches == null) {
                    if (retries == 0) lastUiDump = summarizeVisibleNodes(root)
                    CommandResult.INPUT_NOT_FOUND
                } else {
                    CommandResult.INPUT_CHANGED
                }
            }
            val clicked = withMatchingNode(root, ::isSendButton) {
                it.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            }
            when (clicked) {
                true -> CommandResult.SENT
                false -> CommandResult.SEND_REJECTED
                null -> {
                    if (retries == 0) lastUiDump = summarizeVisibleNodes(root)
                    CommandResult.SEND_NOT_FOUND
                }
            }
        }
        if (result == CommandResult.SENT || result == CommandResult.SEND_REJECTED || retries == 0) {
            finish(request, result ?: CommandResult.SEND_NOT_FOUND)
        } else {
            schedule(request, RETRY_DELAY_MS) { send(request, retries - 1) }
        }
    }

    private fun withXiaoAiRoot(action: (AccessibilityNodeInfo) -> CommandResult?): CommandResult? {
        val root = rootInActiveWindow ?: return CommandResult.WINDOW_UNAVAILABLE
        return try {
            if (root.packageName?.toString() == XIAOAI_PACKAGE) action(root) else CommandResult.WINDOW_UNAVAILABLE
        } finally {
            recycle(root)
        }
    }

    private fun <T : Any> withMatchingNode(
        node: AccessibilityNodeInfo,
        matches: (AccessibilityNodeInfo) -> Boolean,
        action: (AccessibilityNodeInfo) -> T?,
    ): T? {
        if (node.packageName?.toString() != XIAOAI_PACKAGE) return null
        if (matches(node)) action(node)?.let { return it }
        for (index in 0 until node.childCount) {
            val child = node.getChild(index) ?: continue
            try {
                withMatchingNode(child, matches, action)?.let { return it }
            } finally {
                recycle(child)
            }
        }
        return null
    }

    private fun summarizeVisibleNodes(root: AccessibilityNodeInfo): String {
        val lines = mutableListOf<String>()
        withMatchingNode(root, { it.isVisibleToUser }) { node ->
            val text = if (node.isPassword) "[已隐藏]" else summarize(node.text)
            val description = if (node.isPassword) "[已隐藏]" else summarize(node.contentDescription)
            lines += "class=${summarize(node.className)} | id=${summarize(node.viewIdResourceName)} " +
                "| text=$text | desc=$description"
            true.takeIf { lines.size == MAX_UI_DUMP_NODES }
        }
        return lines.joinToString("\n").ifEmpty { "当前小爱窗口没有可见的无障碍节点。" }
    }

    private fun summarize(value: CharSequence?): String =
        value?.toString()?.replace(WHITESPACE, " ")?.trim()?.take(96)?.ifEmpty { "—" } ?: "—"

    private fun isKeyboardToggleById(node: AccessibilityNodeInfo): Boolean {
        if (!node.isVisibleToUser || !node.isEnabled || !node.isClickable || node.isEditable || isSendButton(node)) {
            return false
        }
        val id = node.viewIdResourceName.orEmpty().substringAfterLast('/')
        return KEYBOARD_ID_PARTS.any { id.contains(it, ignoreCase = true) }
    }

    private fun hasControlLabel(node: AccessibilityNodeInfo, labels: Set<String>): Boolean {
        if (!node.isVisibleToUser || !node.isEnabled || !node.isClickable) return false
        val text = node.text?.toString()?.trim()
        val description = node.contentDescription?.toString()?.trim()
        return labels.any { it.equals(text, ignoreCase = true) || it.equals(description, ignoreCase = true) }
    }

    private fun isSendButton(node: AccessibilityNodeInfo): Boolean {
        if (!node.isVisibleToUser || !node.isEnabled || !node.isClickable || node.isEditable) return false
        val viewId = node.viewIdResourceName.orEmpty().substringAfterLast('/')
        return hasControlLabel(node, SEND_LABELS) ||
            viewId.contains("send", ignoreCase = true) || viewId.contains("submit", ignoreCase = true)
    }

    @Suppress("DEPRECATION") // API 33+ no longer pools nodes. Older releases still require recycling.
    private fun recycle(node: AccessibilityNodeInfo) = node.recycle()

    companion object {
        private const val TAG = "SuperXiaoAiBridge"
        private const val ACTION_VOICE_ASSIST = "android.intent.action.VOICE_ASSIST"
        private const val XIAOAI_PACKAGE = "com.miui.voiceassist"
        private const val SEND_RETRIES = 3
        private const val FALLBACK_RETRIES = 2
        private const val RETRY_DELAY_MS = 350L
        private const val MAX_UI_DUMP_NODES = 12
        private val WHITESPACE = Regex("\\s+")
        private val ENTRY_POINT_NAMES = listOf("main", "launcher", "chat", "assistant")
        private val KEYBOARD_ID_PARTS = listOf("keyboard", "input", "text", "edit")
        private val KEYBOARD_LABELS = setOf("键盘", "输入", "打字", "键盘输入", "切换到键盘", "切换到键盘输入")
        private val SEND_LABELS = setOf("发送", "确认", "发送消息", "Send")

        @Volatile
        var instance: SuperXiaoAiBridgeService? = null
            private set
    }
}
