package com.xuan.pet

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import kotlin.math.sqrt

/** 长期记忆（参考 LivingMemory 移植）：
 * 自动整理（每 N 轮 LLM 总结）/ 关键词+可选向量 RRF 召回 / 生命周期（访问强化、按天衰减、低强度归档）/ 手动维护。
 * 全部存 filesDir/memory.json。
 */
class MemoryStore(private val context: Context) {

    data class Item(
        val id: Long,
        var text: String,
        var createdAt: Long,
        var lastAccess: Long,
        var strength: Float = 1f,
        var archived: Boolean = false,
        var vector: FloatArray? = null,
    )

    private val file = File(context.filesDir, "memory.json")
    private val items = ArrayList<Item>()
    private val lock = Any()

    companion object {
        private const val ARCHIVE_BELOW = 0.15f
        private const val DECAY_PER_DAY = 0.02f
        private const val REINFORCE = 0.15f
    }

    init { load() }

    // ---------- 持久化 ----------

    private fun load() {
        runCatching {
            val arr = JSONObject(file.readText()).getJSONArray("items")
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                val vecArr = o.optJSONArray("vector")
                items += Item(
                    id = o.getLong("id"),
                    text = o.getString("text"),
                    createdAt = o.getLong("created_at"),
                    lastAccess = o.optLong("last_access", o.getLong("created_at")),
                    strength = o.optDouble("strength", 1.0).toFloat(),
                    archived = o.optBoolean("archived", false),
                    vector = if (vecArr != null) FloatArray(vecArr.length()) { j -> vecArr.getDouble(j).toFloat() } else null,
                )
            }
        }
    }

    private fun save() = runCatching {
        val arr = JSONArray()
        for (it in items) {
            val o = JSONObject()
                .put("id", it.id).put("text", it.text)
                .put("created_at", it.createdAt).put("last_access", it.lastAccess)
                .put("strength", it.strength.toDouble()).put("archived", it.archived)
            it.vector?.let { v -> o.put("vector", JSONArray().also { a -> for (x in v) a.put(x.toDouble()) }) }
            arr.put(o)
        }
        file.writeText(JSONObject().put("items", arr).toString())
    }

    // ---------- 生命周期 ----------

    /** 按未访问天数衰减；低于阈值自动归档（保留原文，不再召回） */
    private fun decay(now: Long) {
        var changed = false
        for (it in items) {
            if (it.archived) continue
            val days = (now - it.lastAccess) / 86400_000f
            if (days >= 1f) {
                it.strength -= DECAY_PER_DAY * days
                it.lastAccess = now - (now - it.lastAccess) % 86400_000  // 记录已衰减到当天
                if (it.strength < ARCHIVE_BELOW) it.archived = true
                changed = true
            }
        }
        if (changed) save()
    }

    // ---------- 关键词 ----------

    private fun grams(s: String): Set<String> {
        val t = s.lowercase().filter { it.isLetterOrDigit() }
        val g = HashSet<String>()
        for (i in t.indices) {
            g.add(t[i].toString())
            if (i + 1 < t.length) g.add(t.substring(i, i + 2))
        }
        return g
    }

    private fun keywordScore(queryG: Set<String>, item: Item): Float {
        if (queryG.isEmpty()) return 0f
        val g = grams(item.text)
        val hit = queryG.count { it in g }
        return hit.toFloat() / queryG.size
    }

    private fun cosine(a: FloatArray, b: FloatArray): Float {
        val n = minOf(a.size, b.size)
        if (n == 0) return 0f
        var dot = 0f; var na = 0f; var nb = 0f
        for (i in 0 until n) { dot += a[i] * b[i]; na += a[i] * a[i]; nb += b[i] * b[i] }
        return if (na > 0 && nb > 0) dot / (sqrt(na) * sqrt(nb)) else 0f
    }

    // ---------- 召回 ----------

    /** 关键词 + 可选向量 RRF 融合，返回 topK；被召回的记忆访问强化。子线程调用。 */
    fun recall(query: String, k: Int, llm: LlmClient? = null): List<Item> {
        synchronized(lock) {
            val now = System.currentTimeMillis()
            decay(now)
            val candidates = items.filter { !it.archived }
            if (candidates.isEmpty() || k <= 0) return emptyList()

            val qg = grams(query)
            val kw = candidates.map { keywordScore(qg, it) }
            val qv = llm?.embed(query)
            val vec = if (qv != null) candidates.map { it.vector?.let { v -> cosine(qv, v) } ?: 0f } else null

            // RRF 融合排序
            fun ranks(scores: List<Float>): IntArray {
                val order = scores.indices.sortedByDescending { scores[it] }
                val r = IntArray(scores.size)
                for ((rank, idx) in order.withIndex()) r[idx] = rank
                return r
            }
            val rk = ranks(kw)
            val rv = vec?.let { ranks(it) }
            val fused = candidates.indices.map { i ->
                val s = 1.0 / (60 + rk[i]) + (if (rv != null) 1.0 / (60 + rv[i]) else 0.0)
                // 完全无关键词重叠且无向量时，给很低的底分，避免强行召回无关记忆
                if (kw[i] <= 0f && vec == null) 0.0 else s
            }
            val top = fused.indices.sortedByDescending { fused[it] }
                .take(k).filter { fused[it] > 0.0 }
            val result = top.map { candidates[it] }
            for (it in result) {
                it.strength = (it.strength + REINFORCE).coerceAtMost(1.5f)
                it.lastAccess = now
            }
            if (result.isNotEmpty()) save()
            return result
        }
    }

    // ---------- 写入 ----------

    /** 添加一条记忆（手动或自动总结）。embEnabled 时顺带算向量。 */
    fun add(text: String, llm: LlmClient? = null): Item {
        val t = text.trim()
        require(t.isNotEmpty()) { "记忆内容不能为空" }
        synchronized(lock) {
            val now = System.currentTimeMillis()
            val item = Item(
                id = now * 1000 + (0..999).random(),
                text = t, createdAt = now, lastAccess = now,
                vector = llm?.embed(t),
            )
            items += item
            save()
            return item
        }
    }

    /** 让 LLM 把一段对话整理成长期记忆（逐条提取用户事实）。返回新增条数。 */
    fun summarize(llm: LlmClient, convo: List<LlmClient.Msg>): Int {
        if (convo.isEmpty()) return 0
        val text = convo.joinToString("\n") { (if (it.role == "user") "用户" else "小雪") + "：" + it.content }
        val prompt = """
            请把下面的对话整理成长期记忆，供以后陪伴用户时回忆。要求：
            1. 逐条提取关于用户的事实（昵称、生日、喜好、习惯、约定、计划、正在做的事、情绪状态），禁止遗漏；
            2. 也记录用户与小雪之间的重要互动和约定；
            3. 每行一条，最多 8 条，每条一句话，不要编号不要解释；
            4. 如果对话里没有值得长期记住的内容，只输出「无」。
            对话：
            $text
        """.trimIndent()
        val out = llm.chat(
            listOf(LlmClient.Msg("system", "你是记忆整理助手，只输出记忆条目。"),
                LlmClient.Msg("user", prompt)), 800)
        val lines = out.lines().map { it.trim().trimStart('-', '•', '*', '·') }
            .filter { it.isNotBlank() && it.length > 3 && it != "无" && !it.startsWith("没有") }
        for (l in lines) add(l, llm)
        return lines.size
    }

    // ---------- 维护 ----------

    fun list(): List<Item> = synchronized(lock) { items.sortedByDescending { it.createdAt } }

    fun delete(id: Long): Boolean = synchronized(lock) {
        val ok = items.removeAll { it.id == id }
        if (ok) save()
        ok
    }

    fun clear() = synchronized(lock) { items.clear(); save() }

    fun count(): Int = synchronized(lock) { items.size }
}
