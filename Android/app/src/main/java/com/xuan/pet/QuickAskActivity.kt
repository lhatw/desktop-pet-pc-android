package com.xuan.pet

import android.app.Dialog
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.view.Gravity
import android.view.ViewGroup
import android.view.Window
import android.widget.*
import androidx.appcompat.app.AppCompatActivity

/** 双击桌宠弹出的快捷提问框：粉彩圆角卡片，问完即关，回答走桌宠气泡 + 语音 */
class QuickAskActivity : AppCompatActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        showDialog()
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun showDialog() {
        val dialog = Dialog(this)
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE)
        dialog.setCanceledOnTouchOutside(true)
        dialog.setOnCancelListener { finish() }

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(22), dp(20), dp(22), dp(18))
            background = GradientDrawable().apply { cornerRadius = dp(22).toFloat(); setColor(Color.WHITE) }
        }
        card.addView(TextView(this).apply {
            text = "和她说句话"; textSize = 18f; setTextColor(Color.rgb(74, 59, 82)); typeface = Typeface.DEFAULT_BOLD
        })
        card.addView(TextView(this).apply {
            text = "她会认真听完，再回答你哦"; textSize = 12f; setTextColor(Color.rgb(178, 132, 160))
            setPadding(0, dp(4), 0, dp(14))
        })
        val input = EditText(this).apply {
            hint = "想对她说什么？"; textSize = 15f
            setTextColor(Color.rgb(74, 59, 82)); setHintTextColor(Color.rgb(200, 160, 180))
            background = GradientDrawable().apply { cornerRadius = dp(14).toFloat(); setColor(0xFFF9EEF4.toInt()) }
            setPadding(dp(16), dp(12), dp(16), dp(12))
            maxLines = 3
        }
        card.addView(input)

        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.END; setPadding(0, dp(16), 0, 0)
        }
        row.addView(TextView(this).apply {
            text = "取消"; textSize = 15f; setTextColor(Color.rgb(150, 130, 140))
            setPadding(dp(16), dp(10), dp(16), dp(10))
            setOnClickListener { dialog.dismiss() }
        })
        row.addView(TextView(this).apply {
            text = "发送"; textSize = 15f; setTextColor(Color.WHITE); typeface = Typeface.DEFAULT_BOLD
            background = GradientDrawable().apply {
                cornerRadius = dp(22).toFloat()
                orientation = GradientDrawable.Orientation.TL_BR
                colors = intArrayOf(0xFFFF87B2.toInt(), 0xFFF2609A.toInt())
            }
            setPadding(dp(22), dp(10), dp(22), dp(10))
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { marginStart = dp(12) }
            setOnClickListener {
                val text = input.text.toString().trim()
                dialog.dismiss()
                if (text.isNotEmpty()) ask(text) else finish()
            }
        })
        card.addView(row)

        dialog.setContentView(card)
        dialog.window?.apply {
            setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
            setLayout((resources.displayMetrics.widthPixels * 0.86f).toInt(), ViewGroup.LayoutParams.WRAP_CONTENT)
            setGravity(Gravity.CENTER)
        }
        dialog.show()
    }

    private fun ask(text: String) {
        val view = PetService.instance?.view
        if (view == null) { finish(); return }
        view.setState("heart", 2.0f)
        view.say("嗯……让我想想。", 2500, voice = false)   // 过渡语只上气泡，不进语音
        ChatEngine(this).ask(text) { reply, err ->
            val v = PetService.instance?.view
            if (reply != null) {
                v?.setState("happy", 2.5f)
                v?.say(reply, 7000)
            } else {
                v?.setState("confused", 3.0f)
                v?.say("唔……${err ?: "出错了"}", 6000)
            }
        }
        finish()
    }
}
