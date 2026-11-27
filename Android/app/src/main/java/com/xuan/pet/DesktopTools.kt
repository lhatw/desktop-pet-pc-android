package com.xuan.pet

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** 番茄钟 + 待办清单 —— 从 desktop_tools.py 直译 */
class DesktopTools(context: Context) {

    // ---------- 番茄钟 ----------
    class Pomodoro {
        var active = false; private set
        var total = 0; private set
        private var endTs = 0L
        fun start(minutes: Int) { total = minutes * 60; endTs = System.currentTimeMillis() / 1000 + total; active = true }
        fun stop() { active = false; endTs = 0 }
        fun remaining() = if (active) maxOf(0, (endTs - System.currentTimeMillis() / 1000).toInt()) else 0
        fun progress(): Float = if (active && total > 0) (1f - remaining().toFloat() / total).coerceIn(0f, 1f) else 0f
        fun done() = active && System.currentTimeMillis() / 1000 >= endTs
    }
    val pomodoro = Pomodoro()

    fun fmtClock(sec: Int): String {
        val m = sec / 60; val s = sec % 60
        return "%02d:%02d".format(m, s)
    }

    // ---------- 待办 ----------
    private val todoFile = File(context.filesDir, "todos.json")
    data class Item(val text: String, var done: Boolean)
    val items = ArrayList<Item>()

    init { loadTodos() }

    private fun loadTodos() {
        runCatching {
            val arr = JSONObject(todoFile.readText()).getJSONArray("items")
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                items.add(Item(o.getString("text"), o.optBoolean("done", false)))
            }
        }
    }

    private fun saveTodos() = runCatching {
        val arr = JSONArray()
        for (it in items) arr.put(JSONObject().put("text", it.text).put("done", it.done))
        todoFile.writeText(JSONObject().put("items", arr).toString())
    }

    fun addTodo(text: String): Boolean {
        val t = text.trim()
        if (t.isEmpty()) return false
        items.add(Item(t, false))
        saveTodos()
        return true
    }

    fun toggleTodo(index: Int) {
        if (index in items.indices) { items[index].done = !items[index].done; saveTodos() }
    }

    fun removeTodo(index: Int) {
        if (index in items.indices) { items.removeAt(index); saveTodos() }
    }

    fun todosBrief(): String {
        if (items.isEmpty()) return "待办清单是空的哦，要不要加一条？"
        val undone = items.filterNot { it.done }
        val doneN = items.size - undone.size
        if (undone.isEmpty()) return "全部完成啦！$doneN 项都做完了，你好厉害～"
        val head = undone.take(3).joinToString("、") { it.text }
        val more = if (undone.size > 3) " 等 ${undone.size} 项" else ""
        return "还没做完：$head$more（已完成 $doneN 项）"
    }

    fun todosFull(): String {
        if (items.isEmpty()) return "（空）"
        return items.mapIndexed { i, it ->
            "${i + 1}. ${if (it.done) "✓" else "○"} ${it.text}"
        }.joinToString("\n")
    }
}

private fun JSONObject.optBoolean(name: String, def: Boolean): Boolean =
    if (has(name)) try { getBoolean(name) } catch (_: Exception) { def } else def
