package com.xuan.pet

import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** OpenAI 兼容客户端：/chat/completions 与 /embeddings。同步阻塞，须在子线程调用。 */
class LlmClient(private val prefs: Prefs) {

    data class Msg(val role: String, val content: String)

    private fun post(url: String, apiKey: String, body: JSONObject, readTimeout: Int): JSONObject {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            doOutput = true
            setRequestProperty("Authorization", "Bearer $apiKey")
            setRequestProperty("Content-Type", "application/json")
            connectTimeout = 15000
            this.readTimeout = readTimeout
        }
        conn.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        val code = conn.responseCode
        val text = (if (code == 200) conn.inputStream else conn.errorStream)?.use {
            it.readBytes().toString(Charsets.UTF_8)
        } ?: ""
        if (code != 200) error("HTTP $code：${text.take(200)}")
        return JSONObject(text)
    }

    private fun chatUrl(): String {
        val b = prefs.llmBaseUrl.trim().trimEnd('/')
        return if (b.endsWith("/chat/completions")) b else "$b/chat/completions"
    }

    /** 普通对话，返回文本 */
    fun chat(messages: List<Msg>, maxTokens: Int = 400): String {
        val arr = JSONArray()
        for (m in messages) arr.put(JSONObject().put("role", m.role).put("content", m.content))
        val body = JSONObject()
            .put("model", prefs.llmModel)
            .put("messages", arr)
            .put("max_tokens", maxTokens)
            .put("stream", false)
        val resp = post(chatUrl(), prefs.llmApiKey, body, 60000)
        return resp.getJSONArray("choices").getJSONObject(0)
            .getJSONObject("message").getString("content").trim()
    }

    /** 语义向量；未启用/失败返回 null（调用方降级为关键词召回） */
    fun embed(text: String): FloatArray? {
        if (!prefs.embEnabled || prefs.embApiKey.isBlank()) return null
        return runCatching {
            val b = prefs.embBaseUrl.trim().trimEnd('/')
            val body = JSONObject().put("model", prefs.embModel).put("input", text)
            val resp = post("$b/embeddings", prefs.embApiKey, body, 30000)
            val arr = resp.getJSONArray("data").getJSONObject(0).getJSONArray("embedding")
            FloatArray(arr.length()) { i -> arr.getDouble(i).toFloat() }
        }.getOrNull()
    }

    /** 测试连接：发一条最小对话，返回 null 表示成功，否则错误信息 */
    fun testConnection(): String? = runCatching {
        chat(listOf(Msg("user", "你好")), 8)
        null
    }.getOrElse { it.message ?: "未知错误" }
}
