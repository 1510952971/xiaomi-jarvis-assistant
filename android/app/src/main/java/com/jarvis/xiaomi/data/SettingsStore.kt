package com.jarvis.xiaomi.data

import android.content.Context

class SettingsStore(context: Context) {
    private val prefs = context.getSharedPreferences("jarvis_prefs", Context.MODE_PRIVATE)

    var serverUrl: String
        get() = prefs.getString("server_url", DEFAULT_SERVER_URL) ?: DEFAULT_SERVER_URL
        set(value) = prefs.edit().putString("server_url", value.trim().trimEnd('/')).apply()

    var apiToken: String
        get() = prefs.getString("api_token", DEFAULT_TOKEN) ?: DEFAULT_TOKEN
        set(value) = prefs.edit().putString("api_token", value.trim()).apply()

    fun getPackageWhitelist(): Set<String> = DEFAULT_WHITELIST_PACKAGES

    fun getKeywordWhitelist(): List<String> = DEFAULT_KEYWORDS

    companion object {
        const val DEFAULT_SERVER_URL = "http://192.168.1.100:18790"
        const val DEFAULT_TOKEN = "dev-jarvis-token"

        val DEFAULT_WHITELIST_PACKAGES = setOf(
            "com.MobileTicket",             // 铁路12306
            "com.umetrip.android.msky.app", // 航旅纵横
            "com.cainiao.wireless",         // 菜鸟
            "com.android.mms",              // 小米短信
            "ctrip.android.view",           // 携程
            "com.Qunar",                    // 去哪儿
        )

        val DEFAULT_KEYWORDS = listOf(
            "出票", "车票", "高铁", "动车", "航班", "机票", "登机",
            "取件码", "丰巢", "菜鸟", "驿站", "账单", "还款",
        )
    }
}
