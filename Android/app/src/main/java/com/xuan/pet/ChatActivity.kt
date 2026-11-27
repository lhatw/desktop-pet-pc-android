package com.xuan.pet

import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.appcompat.app.AppCompatActivity

/** 聊天页面 —— 粉彩风格：头像气泡、打字动画、圆角输入栏；回答同步到桌宠气泡与语音 */
class ChatActivity : AppCompatActivity() {

    private lateinit var engine: ChatEngine
    private lateinit var msgBox: LinearLayout
    private lateinit var scroll: ScrollView
    private lateinit var input: EditText
    private lateinit var sendBtn: TextView
    private lateinit var statusLabel: TextView

    private val ui = Handler(Looper.getMainLooper())
    private var typingAnim = false
    private var pendingBubble: TextView? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        engine = ChatEngine(this)
        buildUi()
        for (m in engine.history) addBubble(m.role, m.content)
        if (engine.history.isEmpty()) {
            addBubble("assistant", "哼，终于肯来找我聊天啦？想说什么就说吧。")
        }
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun avatar(size: Int, textSize: Float): TextView = TextView(this).apply {
        text = "雪"; gravity = Gravity.CENTER; setTextColor(Color.WHITE)
        this.textSize = textSize; typeface = Typeface.DEFAULT_BOLD
        background = GradientDrawable().apply {
            shape = GradientDrawable.OVAL
            orientation = GradientDrawable.Orientation.TL_BR
            colors = intArrayOf(0xFFFF9EC4.toInt(), 0xFFF2679E.toInt())
        }
        layoutParams = LinearLayout.LayoutParams(dp(size), dp(size))
    }

    private fun buildUi() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = GradientDrawable().apply {
                orientation = GradientDrawable.Orientation.TL_BR
                colors = intArrayOf(0xFFFDF2F7.toInt(), 0xFFFBE4EF.toInt())
            }
        }
        setContentView(root)

        // ---------- 顶栏 ----------
        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(14), dp(12), dp(14), dp(12))
        }
        bar.addView(TextView(this).apply {
            text = "←"; textSize = 22f; setTextColor(Color.rgb(74, 59, 82))
            setPadding(dp(4), 0, dp(14), 0)
            setOnClickListener { finish() }
        })
        bar.addView(avatar(40, 16f))
        val titleCol = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        titleCol.addView(TextView(this).apply {
            text = "小雪"; textSize = 18f; setTextColor(Color.rgb(74, 59, 82)); typeface = Typeface.DEFAULT_BOLD
        })
        statusLabel = TextView(this).apply { textSize = 12f; setTextColor(Color.rgb(178, 132, 160)) }
        titleCol.addView(statusLabel)
        bar.addView(titleCol, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = dp(10) })
        bar.addView(TextView(this).apply {
            text = "清空"; textSize = 14f; setTextColor(Color.rgb(214, 106, 148))
            setPadding(dp(12), dp(6), dp(4), dp(6))
            setOnClickListener {
                engine.clearHistory(); msgBox.removeAllViews()
                addBubble("assistant", "哼……记录没了。这次的聊天，我可要认真记着。")
                Toast.makeText(this@ChatActivity, "对话已清空（长期记忆不受影响）", Toast.LENGTH_SHORT).show()
            }
        })
        root.addView(bar)
        root.addView(View(this).apply { setBackgroundColor(0xFFF3DCE7.toInt()) },
            ViewGroup.LayoutParams.MATCH_PARENT, dp(1))

        // ---------- 消息区 ----------
        scroll = ScrollView(this)
        msgBox = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(dp(14), dp(12), dp(14), dp(12))
        }
        scroll.addView(msgBox)
        root.addView(scroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))

        // ---------- 输入栏 ----------
        val bottom = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(12), dp(10), dp(12), dp(12))
        }
        val inputPill = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
            background = GradientDrawable().apply { cornerRadius = dp(24).toFloat(); setColor(0xFFF9EEF4.toInt()) }
            setPadding(dp(16), dp(4), dp(16), dp(4))
        }
        input = EditText(this).apply {
            hint = "和她说点什么…"; textSize = 15f
            setTextColor(Color.rgb(74, 59, 82)); setHintTextColor(Color.rgb(200, 160, 180))
            background = null; maxLines = 4
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        inputPill.addView(input)
        bottom.addView(inputPill, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        sendBtn = TextView(this).apply {
            text = "➤"; textSize = 18f; gravity = Gravity.CENTER; setTextColor(Color.WHITE)
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                orientation = GradientDrawable.Orientation.TL_BR
                colors = intArrayOf(0xFFFF87B2.toInt(), 0xFFF2609A.toInt())
            }
            layoutParams = LinearLayout.LayoutParams(dp(44), dp(44)).apply { marginStart = dp(10) }
            setOnClickListener { doSend() }
        }
        bottom.addView(sendBtn)
        root.addView(bottom)
        refreshStatus()
    }

    private fun refreshStatus() {
        val a = AffinityStore.get(this)
        statusLabel.text = "好感 ${a.tierName()}｜心情：${a.moodLabel()}"
    }

    private fun addBubble(role: String, text: String): TextView {
        val isUser = role == "user"
        val isErr = role == "error"

        val tv = TextView(this).apply {
            this.text = text; textSize = 15.5f
            setTextColor(when {
                isUser -> Color.WHITE
                isErr -> Color.rgb(192, 57, 83)
                else -> Color.rgb(74, 59, 82)
            })
            setPadding(dp(14), dp(10), dp(14), dp(10))
            maxWidth = (resources.displayMetrics.widthPixels * 0.72f).toInt()
            background = GradientDrawable().apply {
                val r = dp(16).toFloat(); val s = dp(4).toFloat()
                cornerRadii = if (isUser) floatArrayOf(r, r, s, s, r, r, r, r)
                              else floatArrayOf(s, s, r, r, r, r, r, r)
                when {
                    isUser -> {
                        orientation = GradientDrawable.Orientation.TL_BR
                        colors = intArrayOf(0xFFFF87B2.toInt(), 0xFFF2609A.toInt())
                    }
                    isErr -> { setColor(0xFFFDECEA.toInt()); setStroke(dp(1), 0xFFF5B7B1.toInt()) }
                    else -> setColor(Color.WHITE)
                }
            }
        }

        val holder = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        if (isUser) {
            holder.gravity = Gravity.END
            holder.addView(tv)
        } else {
            holder.gravity = Gravity.START
            holder.addView(avatar(30, 12f).apply {
                layoutParams = LinearLayout.LayoutParams(dp(30), dp(30)).apply {
                    marginEnd = dp(8); topMargin = dp(2)
                }
            })
            holder.addView(tv)
        }
        val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        lp.gravity = if (isUser) Gravity.END else Gravity.START
        lp.topMargin = dp(10)
        holder.layoutParams = lp
        msgBox.addView(holder)
        scroll.post { scroll.fullScroll(ScrollView.FOCUS_DOWN) }
        return tv
    }

    // ---------- 打字动画 ----------
    private fun startTypingAnim() {
        val dots = arrayOf("…", "……", "………")
        var i = 0
        val r = object : Runnable {
            override fun run() {
                if (!typingAnim) return
                pendingBubble?.text = dots[i % 3]; i++
                ui.postDelayed(this, 450)
            }
        }
        ui.postDelayed(r, 450)
    }

    private fun doSend() {
        val text = input.text.toString().trim()
        if (text.isEmpty()) return
        input.text.clear()
        addBubble("user", text)
        sendBtn.isEnabled = false
        pendingBubble = addBubble("assistant", "…")
        typingAnim = true
        startTypingAnim()

        engine.ask(text) { reply, err ->
            typingAnim = false
            sendBtn.isEnabled = true
            refreshStatus()
            if (reply != null) {
                pendingBubble?.text = reply
                // 联动桌宠：气泡 + 语音 + 开心
                PetService.instance?.view?.let {
                    it.setState("happy", 2.0f)
                    it.say(reply, 6000)
                }
                scroll.post { scroll.fullScroll(ScrollView.FOCUS_DOWN) }
            } else {
                pendingBubble?.text = "（出错了）$err"
                pendingBubble?.setTextColor(Color.rgb(192, 57, 83))
            }
        }
    }
}
