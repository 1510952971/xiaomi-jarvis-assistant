package com.jarvis.xiaomi.data

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.util.concurrent.TimeUnit

class JarvisApiClient(private val settings: SettingsStore) {
    private val client = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .pingInterval(25, TimeUnit.SECONDS)
        .build()

    private val jsonType = "application/json; charset=utf-8".toMediaType()

    private fun authRequest(path: String): Request.Builder = Request.Builder()
        .url("${settings.serverUrl}$path")
        .header("Authorization", "Bearer ${settings.apiToken}")

    fun postEvent(type: String, source: String, title: String, text: String): Result<JSONObject> = runCatching {
        val body = JSONObject()
            .put("type", type)
            .put("source", source)
            .put("title", title)
            .put("text", text)
            .toString()
            .toRequestBody(jsonType)
        val req = authRequest("/api/v1/events").post(body).build()
        client.newCall(req).execute().use { resp ->
            val raw = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) error("HTTP ${resp.code}: $raw")
            JSONObject(raw)
        }
    }

    fun fetchTasks(): Result<List<TaskPlan>> = runCatching {
        val req = authRequest("/api/v1/tasks").get().build()
        client.newCall(req).execute().use { resp ->
            val raw = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) error("HTTP ${resp.code}: $raw")
            val arr = JSONObject(raw).getJSONArray("tasks")
            (0 until arr.length()).map { TaskPlan.fromJson(arr.getJSONObject(it)) }
        }
    }

    fun chooseOption(taskId: String, optionId: String): Result<JSONObject> = runCatching {
        val body = JSONObject().put("option_id", optionId).toString().toRequestBody(jsonType)
        val req = authRequest("/api/v1/tasks/$taskId/choose").post(body).build()
        client.newCall(req).execute().use { resp ->
            val raw = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) error("HTTP ${resp.code}: $raw")
            JSONObject(raw)
        }
    }

    fun fetchPendingActions(): Result<List<DeviceAction>> = runCatching {
        val req = authRequest("/api/v1/device/actions?status=pending").get().build()
        client.newCall(req).execute().use { resp ->
            val raw = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) error("HTTP ${resp.code}: $raw")
            val arr = JSONObject(raw).getJSONArray("actions")
            (0 until arr.length()).map { DeviceAction.fromJson(arr.getJSONObject(it)) }
        }
    }

    fun ackAction(actionId: String, status: String, result: String? = null): Result<Unit> = runCatching {
        val payload = JSONObject().put("status", status)
        if (result != null) payload.put("result", result)
        val req = authRequest("/api/v1/device/actions/$actionId/ack")
            .post(payload.toString().toRequestBody(jsonType))
            .build()
        client.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) error("HTTP ${resp.code}")
        }
    }

    fun openWebSocket(listener: WebSocketListener): WebSocket {
        val wsBase = settings.serverUrl
            .replaceFirst("https://", "wss://")
            .replaceFirst("http://", "ws://")
        val req = Request.Builder()
            .url("$wsBase/ws/device")
            .header("Authorization", "Bearer ${settings.apiToken}")
            .build()
        return client.newWebSocket(req, listener)
    }
}
