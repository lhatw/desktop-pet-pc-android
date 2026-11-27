package com.xuan.pet

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

/** 一套可切换的 AI 配置方案 */
data class AiScheme(val name: String, val baseUrl: String, val apiKey: String, val model: String)

/** 持久化：穿搭 / 尺寸 / 位置 / 语音开关 / 整点报时 */
class Prefs(context: Context) {
    private val sp: SharedPreferences =
        context.getSharedPreferences("xuan_pet", Context.MODE_PRIVATE)

    var outfit: String
        get() = sp.getString("outfit", "uniform") ?: "uniform"
        set(v) = sp.edit().putString("outfit", v).apply()

    // 小/中/大 对应目标高度占屏高比例
    var sizeLabel: String
        get() = sp.getString("size", "中") ?: "中"
        set(v) = sp.edit().putString("size", v).apply()

    // 连续大小：宠物目标高度占屏高的百分比（5~60），滑杆自由调节
    var sizePct: Int
        get() = sp.getInt("size_pct", 30)
        set(v) = sp.edit().putInt("size_pct", v).apply()

    // 对话气泡位置：top / bottom / left / right
    var bubblePos: String
        get() = sp.getString("bubble_pos", "top") ?: "top"
        set(v) = sp.edit().putString("bubble_pos", v).apply()

    var posX: Int
        get() = sp.getInt("x", Int.MIN_VALUE)
        set(v) = sp.edit().putInt("x", v).apply()
    var posY: Int
        get() = sp.getInt("y", Int.MIN_VALUE)
        set(v) = sp.edit().putInt("y", v).apply()

    var voiceEnabled: Boolean
        get() = sp.getBoolean("voice", true)
        set(v) = sp.edit().putBoolean("voice", v).apply()

    var chimeEnabled: Boolean
        get() = sp.getBoolean("chime", true)
        set(v) = sp.edit().putBoolean("chime", v).apply()

    /** 桌宠不透明度百分比 20~100 */
    var alpha: Int
        get() = sp.getInt("alpha", 100)
        set(v) = sp.edit().putInt("alpha", v).apply()

    // ---------- AI 对话（OpenAI 兼容） ----------
    var llmEnabled: Boolean
        get() = sp.getBoolean("llm_enabled", false)
        set(v) = sp.edit().putBoolean("llm_enabled", v).apply()
    var llmBaseUrl: String
        get() = sp.getString("llm_base_url", "https://api.deepseek.com/v1") ?: "https://api.deepseek.com/v1"
        set(v) = sp.edit().putString("llm_base_url", v).apply()
    var llmApiKey: String
        get() = sp.getString("llm_api_key", "") ?: ""
        set(v) = sp.edit().putString("llm_api_key", v).apply()
    var llmModel: String
        get() = sp.getString("llm_model", "deepseek-chat") ?: "deepseek-chat"
        set(v) = sp.edit().putString("llm_model", v).apply()

    // ---------- AI 配置方案（多套保存，随时切换） ----------
    fun aiSchemes(): List<AiScheme> = runCatching {
        val arr = JSONArray(sp.getString("ai_schemes", "[]") ?: "[]")
        (0 until arr.length()).map { i ->
            val o = arr.getJSONObject(i)
            AiScheme(o.getString("name"), o.getString("baseUrl"), o.getString("apiKey"), o.getString("model"))
        }
    }.getOrDefault(emptyList())

    fun setAiSchemes(list: List<AiScheme>) {
        val arr = JSONArray()
        for (s in list) arr.put(JSONObject()
            .put("name", s.name).put("baseUrl", s.baseUrl)
            .put("apiKey", s.apiKey).put("model", s.model))
        sp.edit().putString("ai_schemes", arr.toString()).apply()
    }

    // ---------- 记忆系统 ----------
    var memoryEnabled: Boolean
        get() = sp.getBoolean("memory_enabled", true)
        set(v) = sp.edit().putBoolean("memory_enabled", v).apply()
    var summaryEvery: Int
        get() = sp.getInt("summary_every", 8)
        set(v) = sp.edit().putInt("summary_every", v).apply()
    var recallK: Int
        get() = sp.getInt("recall_k", 3)
        set(v) = sp.edit().putInt("recall_k", v).apply()

    // ---------- 语义召回（Embedding，可选） ----------
    var embEnabled: Boolean
        get() = sp.getBoolean("emb_enabled", false)
        set(v) = sp.edit().putBoolean("emb_enabled", v).apply()
    var embBaseUrl: String
        get() = sp.getString("emb_base_url", "https://api.siliconflow.cn/v1") ?: "https://api.siliconflow.cn/v1"
        set(v) = sp.edit().putString("emb_base_url", v).apply()
    var embApiKey: String
        get() = sp.getString("emb_api_key", "") ?: ""
        set(v) = sp.edit().putString("emb_api_key", v).apply()
    var embModel: String
        get() = sp.getString("emb_model", "BAAI/bge-m3") ?: "BAAI/bge-m3"
        set(v) = sp.edit().putString("emb_model", v).apply()
}
