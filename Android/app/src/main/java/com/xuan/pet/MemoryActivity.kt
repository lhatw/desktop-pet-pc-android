package com.xuan.pet

import android.app.AlertDialog
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.view.Gravity
import android.view.ViewGroup
import android.widget.*
import androidx.appcompat.app.AppCompatActivity
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** 记忆管理页：查看 / 手动记一条 / 删除 / 清空。长期记忆与对话历史互不影响。 */
class MemoryActivity : AppCompatActivity() {

    private lateinit var store: MemoryStore
    private lateinit var listBox: LinearLayout
    private lateinit var countLabel: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = MemoryStore(this)
        buildUi()
        refresh()
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun buildUi() {
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(16), dp(16), dp(32))
        }
        val scroll = ScrollView(this).apply { addView(content) }
        setContentView(scroll)

        content.addView(TextView(this).apply {
            text = "她的长期记忆"; textSize = 22f; setTextColor(Color.rgb(74, 59, 82))
        })
        countLabel = TextView(this).apply {
            textSize = 13f; setTextColor(Color.GRAY); setPadding(0, dp(4), 0, dp(12))
        }
        content.addView(countLabel)

        // ---------- 手动记一条 ----------
        val input = EditText(this).apply {
            hint = "例如：我的生日是 3 月 14 日"; textSize = 15f
        }
        val addBtn = Button(this).apply { text = "记一条" }
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
        }
        input.layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        row.addView(input); row.addView(addBtn)
        content.addView(row)
        addBtn.setOnClickListener {
            val t = input.text.toString().trim()
            if (t.isEmpty()) return@setOnClickListener
            // 手动记忆立即保存；向量在后台补算（若启用语义召回）
            Thread({
                runCatching { store.add(t, LlmClient(Prefs(this@MemoryActivity))) }
                runOnUiThread { input.text.clear(); refresh() }
            }, "mem-add").start()
            Toast.makeText(this, "已记下", Toast.LENGTH_SHORT).show()
        }

        // ---------- 清空 ----------
        content.addView(Button(this).apply {
            text = "清空全部记忆"; textSize = 13f
            setOnClickListener {
                AlertDialog.Builder(this@MemoryActivity)
                    .setTitle("确定清空？")
                    .setMessage("她会忘记所有记住的事，此操作不可恢复。她也会很难过。")
                    .setPositiveButton("清空") { _, _ ->
                        store.clear()
                        AffinityStore.get(this@MemoryActivity).apply { subtract(15); bumpMood(-15) }
                        PetService.instance?.view?.let {
                            it.setState("cry", 3.0f)
                            it.say(Lines.pick("hurt") ?: "", 5000)
                        }
                        refresh()
                    }
                    .setNegativeButton("取消", null).show()
            }
        })

        // ---------- 列表 ----------
        listBox = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(0, dp(12), 0, 0)
        }
        content.addView(listBox)
    }

    private fun refresh() {
        val all = store.list()
        countLabel.text = "共 ${all.size} 条（含归档）｜聊天每满 ${Prefs(this).summaryEvery} 轮自动整理，提问时按相关度召回"
        listBox.removeAllViews()
        if (all.isEmpty()) {
            listBox.addView(TextView(this).apply {
                text = "还没有记忆。多和她聊聊，或在上面手动记一条。"; setTextColor(Color.GRAY)
            })
            return
        }
        val fmt = SimpleDateFormat("MM-dd HH:mm", Locale.getDefault())
        for (item in all) {
            val card = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(14), dp(10), dp(14), dp(10))
                background = GradientDrawable().apply {
                    cornerRadius = dp(12).toFloat()
                    setColor(if (item.archived) Color.rgb(240, 238, 240) else Color.WHITE)
                }
            }
            card.addView(TextView(this).apply {
                text = item.text; textSize = 15f
                setTextColor(if (item.archived) Color.GRAY else Color.rgb(74, 59, 82))
            })
            val meta = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
            }
            meta.addView(TextView(this).apply {
                text = "${fmt.format(Date(item.createdAt))}｜强度 %.2f%s".format(
                    Locale.getDefault(), item.strength, if (item.archived) "｜已归档" else "")
                textSize = 12f; setTextColor(Color.GRAY)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            })
            meta.addView(Button(this).apply {
                text = "删除"; textSize = 12f
                setOnClickListener {
                    store.delete(item.id)
                    AffinityStore.get(this@MemoryActivity).apply { subtract(2); bumpMood(-2) }
                    refresh()
                }
            })
            card.addView(meta)
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = dp(10)
            listBox.addView(card, lp)
        }
    }
}
