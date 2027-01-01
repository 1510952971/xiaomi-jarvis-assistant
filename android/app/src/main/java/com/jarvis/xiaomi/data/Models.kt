package com.jarvis.xiaomi.data

import org.json.JSONArray
import org.json.JSONObject

data class PlanOption(
    val id: String,
    val mode: String,
    val description: String,
    val departureTime: String?,
    val alarmHour: Int?,
    val alarmMinute: Int?,
) {
    companion object {
        fun fromJson(obj: JSONObject): PlanOption = PlanOption(
            id = obj.optString("id"),
            mode = obj.optString("mode"),
            description = obj.optString("description"),
            departureTime = obj.optString("departure_time").takeIf { it.isNotBlank() && it != "null" },
            alarmHour = if (obj.isNull("alarm_hour")) null else obj.optInt("alarm_hour"),
            alarmMinute = if (obj.isNull("alarm_minute")) null else obj.optInt("alarm_minute"),
        )

        fun listFromJson(arr: JSONArray?): List<PlanOption> {
            if (arr == null) return emptyList()
            return (0 until arr.length()).map { fromJson(arr.getJSONObject(it)) }
        }
    }
}

data class TaskPlan(
    val id: String,
    val title: String,
    val eventType: String,
    val status: String,
    val autonomyLevel: String,
    val chosenOptionId: String?,
    val options: List<PlanOption>,
) {
    companion object {
        fun fromJson(obj: JSONObject): TaskPlan = TaskPlan(
            id = obj.optString("id"),
            title = obj.optString("title"),
            eventType = obj.optString("event_type"),
            status = obj.optString("status"),
            autonomyLevel = obj.optString("autonomy_level"),
            chosenOptionId = obj.optString("chosen_option_id").takeIf { it.isNotBlank() && it != "null" },
            options = PlanOption.listFromJson(obj.optJSONArray("options")),
        )
    }
}

data class DeviceAction(
    val id: String,
    val taskId: String?,
    val actionType: String,
    val payload: JSONObject,
    val status: String,
) {
    companion object {
        fun fromJson(obj: JSONObject): DeviceAction = DeviceAction(
            id = obj.optString("id"),
            taskId = obj.optString("task_id").takeIf { it.isNotBlank() && it != "null" },
            actionType = obj.optString("action_type"),
            payload = obj.optJSONObject("payload") ?: JSONObject(),
            status = obj.optString("status"),
        )
    }
}
