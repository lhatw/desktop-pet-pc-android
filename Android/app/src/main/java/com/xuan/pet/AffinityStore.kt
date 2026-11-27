package com.xuan.pet

import android.content.Context
import org.json.JSONObject
import java.io.File

/** 5 档好感度 + 心情系统 —— 好感可增可减。
 *  提升很难：每日收益有上限、单次收益小、档位门槛高；扣分项多（冷落/连戳/删记忆等）。
 *  全进程单例：桌宠视图 / 聊天引擎 / 设置页共用同一份状态，避免互相覆盖。 */
class AffinityStore private constructor(context: Context) {
    private val file = File(context.filesDir, "affinity_v2.json")   // 换文件名 = 老档自然清零

    data class Tier(val need: Int, val name: String)
    companion object {
        val TIERS = listOf(
            Tier(0, "初识"), Tier(250, "熟悉"), Tier(800, "亲近"),
            Tier(2000, "喜欢"), Tier(5000, "独占"),
        )
        val CALL_NAMES = listOf("同学", "你", "笨蛋", "亲爱的", "我的")
        const val DAILY_CAP = 40      // 每天最多涨 40 点
        const val NEGLECT_HIT = 5     // 每冷落一整天扣 5 点

        @Volatile private var inst: AffinityStore? = null
        fun get(context: Context): AffinityStore =
            inst ?: synchronized(this) {
                inst ?: AffinityStore(context.applicationContext).also { inst = it }
            }
    }

    var points = 0
        private set
    var interactions = 0
        private set

    /** 心情 -100（很生气）~ 100（超开心），影响好感增减幅度与台词 */
    var mood = 0
        private set
    private var lastTouch = System.currentTimeMillis()
    private var lastMoodTick = System.currentTimeMillis()
    private var lastNeglectDays = 0
    private var dayKey = ""
    private var gainedToday = 0

    init { load() }

    private fun load() {
        runCatching {
            val o = JSONObject(file.readText())
            points = o.optInt("points", 0)
            interactions = o.optInt("interactions", 0)
            mood = o.optInt("mood", 0)
        }
    }

    fun save() = runCatching {
        file.writeText(JSONObject().apply {
            put("points", points)
            put("interactions", interactions)
            put("mood", mood)
        }.toString())
    }

    /** 重置好感度（手动按钮用） */
    fun reset() {
        points = 0; interactions = 0; mood = 0
        lastTouch = System.currentTimeMillis()
        lastNeglectDays = 0; gainedToday = 0
        save()
    }

    private fun rollDay() {
        val today = java.text.SimpleDateFormat("yyyyMMdd", java.util.Locale.US).format(java.util.Date())
        if (today != dayKey) { dayKey = today; gainedToday = 0 }
    }

    // ---------- 好感增减 ----------

    /** 正向互动：单次收益小、每日有上限、心情好才有加成 */
    fun add(base: Int): Int {
        interactions++
        lastTouch = System.currentTimeMillis()
        lastNeglectDays = 0
        rollDay()
        if (gainedToday >= DAILY_CAP) { save(); return 0 }
        var gain = Math.round(base * (1f + mood / 250f)).coerceAtLeast(1)
        gain = gain.coerceAtMost(DAILY_CAP - gainedToday)
        gainedToday += gain
        points += gain
        save()
        return gain
    }

    /** 负向互动：好感下降（最低 0），不受每日上限限制 */
    fun subtract(base: Int) {
        lastTouch = System.currentTimeMillis()
        lastNeglectDays = 0
        points = maxOf(0, points - base)
        save()
    }

    fun bumpMood(delta: Int) {
        mood = (mood + delta).coerceIn(-100, 100)
        save()
    }

    // ---------- 心情 ----------

    /** 心情分档：2 开心 / 1 不错 / 0 平静 / -1 有点小情绪 / -2 很生气 */
    fun moodBand(): Int = when {
        mood >= 40 -> 2
        mood >= 10 -> 1
        mood > -40 -> 0
        mood > -70 -> -1
        else -> -2
    }

    fun moodLabel(): String = when (moodBand()) {
        2 -> "开心"; 1 -> "不错"; 0 -> "平静"; -1 -> "有点小情绪"; else -> "很生气"
    }

    /** 心情随时间回落：向 0 缓慢回归；冷落 2 小时以上继续走低（最低 -60） */
    fun decayMood() {
        val now = System.currentTimeMillis()
        val dt = now - lastMoodTick
        if (dt < 60_000) return
        lastMoodTick = now
        val minutes = (dt / 60_000).toInt().coerceAtMost(10)
        mood = if (mood > 0) maxOf(0, mood - minutes) else minOf(0, mood + minutes)
        if (now - lastTouch > 7_200_000) mood = maxOf(-60, mood - minutes)
        // 冷落扣分：每满一整天没互动扣 5 点好感
        val idleDays = ((now - lastTouch) / 86_400_000).toInt()
        if (idleDays > lastNeglectDays && idleDays >= 1) {
            lastNeglectDays = idleDays
            points = maxOf(0, points - NEGLECT_HIT)
        }
        save()
    }

    fun tickCompanion(): Int {
        val now = System.currentTimeMillis()
        if (now - lastTouch < 3_600_000) return 0   // 安静陪伴也要求"在场"
        // 一小时没互动即视为陪伴时长：给少量分（受每日上限管着）
        lastTouch = now - 1_800_000   // 半小时前，让下个小时还能再给
        rollDay()
        if (gainedToday >= DAILY_CAP) return 0
        val gain = 2
        gainedToday += gain
        points += gain
        save()
        return gain
    }

    fun tier(): Int {
        var idx = 0
        for (i in TIERS.indices) if (points >= TIERS[i].need) idx = i
        return idx
    }

    fun tierName() = TIERS[tier()].name
    fun callName() = CALL_NAMES[tier()]

    fun progress(): Triple<Float, Int, String> {
        val t = tier()
        if (t >= TIERS.size - 1) return Triple(1f, 0, "已满")
        val cur = TIERS[t].need
        val next = TIERS[t + 1]
        val span = next.need - cur
        val p = if (span > 0) (points - cur).toFloat() / span else 1f
        return Triple(p.coerceIn(0f, 1f), maxOf(0, next.need - points), next.name)
    }

    fun summary(): String {
        val (p, need, nxt) = progress()
        val n = (p * 10).toInt()
        val bar = "█".repeat(n) + "░".repeat(10 - n)
        val moodPart = "心情：${moodLabel()}"
        return if (need == 0) "好感度 $points｜${tierName()}｜$moodPart｜$bar 已是最高档"
        else "好感度 $points｜${tierName()}｜$moodPart｜$bar 距「$nxt」还差 $need"
    }
}

private fun JSONObject.optInt(name: String, def: Int): Int =
    if (has(name)) try { getInt(name) } catch (_: Exception) { def } else def
