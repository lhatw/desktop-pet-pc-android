package com.xuan.pet

import android.content.Context
import android.os.Handler
import android.os.Looper
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** 对话引擎：人设 + 好感度 + 召回记忆注入，历史持久化，每 N 轮触发长期记忆整理。 */
class ChatEngine(private val context: Context) {

    private val prefs = Prefs(context)
    private val llm = LlmClient(prefs)
    private val memory = MemoryStore(context)
    private val affinity = AffinityStore.get(context)
    private val historyFile = File(context.filesDir, "chat_history.json")
    private val mainHandler = Handler(Looper.getMainLooper())

    /** 完整历史（含 system 之外的 user/assistant 消息），用于聊天页展示与上下文 */
    val history = ArrayList<LlmClient.Msg>()
    private var turnsSinceSummary = 0

    companion object {
        private const val WINDOW = 20   // 发送给模型的最近消息条数
        private const val KEEP = 200    // 本地历史保留上限
    }

    init { loadHistory() }

    fun isReady() = prefs.llmEnabled && prefs.llmApiKey.isNotBlank()

    fun memoryStore() = memory

    // ---------- 历史 ----------

    private fun loadHistory() {
        runCatching {
            val arr = JSONObject(historyFile.readText()).getJSONArray("history")
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                history += LlmClient.Msg(o.getString("role"), o.getString("content"))
            }
        }
    }

    private fun saveHistory() = runCatching {
        while (history.size > KEEP) history.removeAt(0)
        val arr = JSONArray()
        for (m in history) arr.put(JSONObject().put("role", m.role).put("content", m.content))
        historyFile.writeText(JSONObject().put("history", arr).toString())
    }

    fun clearHistory() {
        history.clear()
        saveHistory()
        affinity.subtract(5)    // 聊天记录说删就删，好感倒扣
        affinity.bumpMood(-4)
    }

    // ---------- 人设 ----------

    private fun buildSystem(recalled: List<MemoryStore.Item>): String {
        val sb = StringBuilder()
        sb.append("你是「小雪」，住在用户手机桌面上的桌宠女孩。性格傲娇、嘴硬心软、带一点点占有欲，")
        sb.append("说话简短口语化，每次回答一到两句话，像亲密伴侣一样自然，不要书面腔，不要说教。")
        sb.append("当前对用户的称呼是「").append(affinity.callName()).append("」。")
        sb.append("你现在的心情是「").append(affinity.moodLabel())
            .append("」：心情好时更黏人更甜，心情差时傲娇带刺，回答要符合当前心情。")
        sb.append("用户没要求时不要主动提自己是 AI。")
        if (recalled.isNotEmpty()) {
            sb.append("\n\n以下是你记得的关于用户的往事，回答相关话题时自然带出，不要生硬背诵：")
            for (m in recalled) sb.append("\n- ").append(m.text)
        }
        return sb.toString()
    }

    // ---------- 提问 ----------

    /**
     * @param onResult 主线程回调：成功 (reply, null)，失败 (null, errorMessage)
     */
    fun ask(input: String, onResult: (String?, String?) -> Unit) {
        val text = input.trim()
        if (text.isEmpty()) return
        if (!isReady()) {
            mainHandler.post { onResult(null, "还没给我接上大脑哦：去设置页开启 AI 对话并填 API Key") }
            return
        }
        Thread({
            try {
                val recalled = if (prefs.memoryEnabled) memory.recall(text, prefs.recallK, llm) else emptyList()
                val messages = ArrayList<LlmClient.Msg>()
                messages += LlmClient.Msg("system", buildSystem(recalled))
                messages += history.takeLast(WINDOW)
                messages += LlmClient.Msg("user", text)
                val reply = llm.chat(messages)

                history += LlmClient.Msg("user", text)
                history += LlmClient.Msg("assistant", reply)
                saveHistory()

                // 每 N 轮把近期对话整理成长期记忆（失败不影响对话）
                turnsSinceSummary++
                if (prefs.memoryEnabled && turnsSinceSummary >= prefs.summaryEvery.coerceAtLeast(2)) {
                    turnsSinceSummary = 0
                    runCatching { memory.summarize(llm, history.takeLast(WINDOW)) }
                }
                mainHandler.post {
                    affinity.add(2)      // 聊得开心，好感+心情都涨
                    affinity.bumpMood(6)
                    onResult(reply, null)
                }
            } catch (e: Exception) {
                val msg = e.message ?: "网络错误"
                mainHandler.post {
                    affinity.bumpMood(-3)   // 聊崩了她会郁闷
                    onResult(null, msg)
                }
            }
        }, "llm-chat").start()
    }
}
