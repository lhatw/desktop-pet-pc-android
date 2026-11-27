package com.xuan.pet

import android.app.AlertDialog
import android.content.Intent
import android.os.Bundle
import androidx.appcompat.app.AppCompatActivity

/** 透明入口：弹出菜单对话框，把操作发给 PetService */
class MenuActivity : AppCompatActivity() {

    private val outfits = listOf(
        "uniform" to "水手服", "summer" to "夏季私服", "winter" to "冬季毛衣",
        "dress" to "白色连衣裙", "pajama" to "家居睡衣", "maid" to "女仆装", "lolita" to "洛丽塔",
    )

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val view = PetService.instance?.view
        if (view == null) {
            // 服务没在运行，先拉起
            startService(Intent(this, PetService::class.java))
            finish()
            return
        }
        showMainMenu(view)
    }

    private fun send(action: String, value: Any? = null) {
        val i = Intent(this, PetService::class.java).putExtra(PetService.EXTRA_ACTION, action)
        when (value) {
            is String -> i.putExtra(PetService.EXTRA_VALUE, value)
            is Int -> i.putExtra(PetService.EXTRA_VALUE, value)
            is Boolean -> i.putExtra(PetService.EXTRA_VALUE, value)
        }
        startService(i)
    }

    private fun showMainMenu(view: PetOverlayView) {
        val items = mutableListOf(
            view.affinity.summary(),
            "换装 →",
            "尺寸 →",
            "番茄钟 →",
            "待办清单 →",
            "和她聊天 →",
            "记忆管理 →",
            "让她说话：${if (view.prefs.voiceEnabled) "开" else "关"}",
            "整点报时：${if (view.prefs.chimeEnabled) "开" else "关"}",
            "设置 →",
            "退出",
        )
        AlertDialog.Builder(this)
            .setTitle("小雪")
            .setItems(items.toTypedArray()) { _, which ->
                when (items[which]) {
                    items[0] -> { showMainMenu(view) }
                    "换装 →" -> pickOutfit(view)
                    "尺寸 →" -> pickSize(view)
                    "番茄钟 →" -> pickPomodoro(view)
                    "待办清单 →" -> pickTodo(view)
                    "和她聊天 →" -> { startActivity(Intent(this, ChatActivity::class.java)); finish() }
                    "记忆管理 →" -> { startActivity(Intent(this, MemoryActivity::class.java)); finish() }
                    "让她说话：开" -> { view.prefs.voiceEnabled = false; send(PetService.A_VOICE, false); showMainMenu(view) }
                    "让她说话：关" -> { view.prefs.voiceEnabled = true; send(PetService.A_VOICE, true); showMainMenu(view) }
                    "整点报时：开" -> { view.prefs.chimeEnabled = false; send(PetService.A_CHIME, false); showMainMenu(view) }
                    "整点报时：关" -> { view.prefs.chimeEnabled = true; send(PetService.A_CHIME, true); showMainMenu(view) }
                    "设置 →" -> { startActivity(Intent(this, SettingsActivity::class.java)); finish() }
                    "退出" -> { send(PetService.A_QUIT); finish() }
                }
            }
            .setOnCancelListener { finish() }
            .show()
    }

    private fun pickOutfit(view: PetOverlayView) {
        val labels = outfits.map { "${it.second}${if (it.first == view.currentOutfit()) " ✓" else ""}" }
        AlertDialog.Builder(this).setTitle("换装")
            .setItems(labels.toTypedArray()) { _, i -> send(PetService.A_OUTFIT, outfits[i].first); finish() }
            .setOnCancelListener { finish() }.show()
    }

    private fun pickSize(view: PetOverlayView) {
        val labels = listOf("小", "中", "大").map { "$it${if (it == view.prefs.sizeLabel) " ✓" else ""}" }
        AlertDialog.Builder(this).setTitle("尺寸")
            .setItems(labels.toTypedArray()) { _, i -> send(PetService.A_SIZE, listOf("小","中","大")[i]); finish() }
            .setOnCancelListener { finish() }.show()
    }

    private fun pickPomodoro(view: PetOverlayView) {
        val labels = if (view.tools.pomodoro.active)
            listOf("25 分钟", "45 分钟", "15 分钟", "停止（还剩 ${view.tools.fmtClock(view.tools.pomodoro.remaining())}）")
        else listOf("25 分钟", "45 分钟", "15 分钟")
        AlertDialog.Builder(this).setTitle("番茄钟")
            .setItems(labels.toTypedArray()) { _, i ->
                if (labels[i].startsWith("停止")) send(PetService.A_POMO_STOP)
                else send(PetService.A_POMO, labels[i].substringBefore(" ").toInt())
                finish()
            }.setOnCancelListener { finish() }.show()
    }

    private fun pickTodo(view: PetOverlayView) {
        val items = listOf("查看", "添加一条…", "标记完成…", "删除一条…")
        AlertDialog.Builder(this).setTitle("待办清单")
            .setItems(items.toTypedArray()) { _, i ->
                when (i) {
                    0 -> { send(PetService.A_TODO_VIEW); finish() }
                    1 -> promptAddTodo()
                    2 -> pickToggleTodo(view, toggle = true)
                    else -> pickToggleTodo(view, toggle = false)
                }
            }.setOnCancelListener { finish() }.show()
    }

    private fun promptAddTodo() {
        val et = android.widget.EditText(this)
        AlertDialog.Builder(this).setTitle("添加待办").setView(et)
            .setPositiveButton("确定") { _, _ ->
                val t = et.text?.toString() ?: ""
                send(PetService.A_TODO_ADD, t)
                finish()
            }.setNegativeButton("取消") { _, _ -> finish() }
            .setOnCancelListener { finish() }.show()
    }

    private fun pickToggleTodo(view: PetOverlayView, toggle: Boolean) {
        if (view.tools.items.isEmpty()) {
            view.say(Lines.pick("todo_none") ?: "", 3000)
            finish(); return
        }
        val labels = view.tools.items.mapIndexed { i, it ->
            "${i + 1}. ${if (it.done) "✓" else "○"} ${it.text}"
        }
        AlertDialog.Builder(this).setTitle(if (toggle) "标记完成" else "删除")
            .setItems(labels.toTypedArray()) { _, i ->
                if (toggle) {
                    view.tools.toggleTodo(i)
                    if (view.tools.items[i].done) { view.say("做完一项啦，真棒！", 3500) }
                } else {
                    view.tools.removeTodo(i)
                }
                finish()
            }.setOnCancelListener { finish() }.show()
    }
}
