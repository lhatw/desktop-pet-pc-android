package com.xuan.pet

import android.app.AlertDialog
import android.content.Intent
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.view.Gravity
import android.view.ViewGroup
import android.widget.*
import androidx.appcompat.app.AppCompatActivity

/** 配置页面：好感度 / 不透明度 / 尺寸 / 换装 / 语音 / 整点报时 */
class SettingsActivity : AppCompatActivity() {

    private lateinit var prefs: Prefs

    private val outfits = listOf(
        "uniform" to "水手服", "summer" to "夏季私服", "winter" to "冬季毛衣",
        "dress" to "白色连衣裙", "pajama" to "家居睡衣", "maid" to "女仆装", "lolita" to "洛丽塔",
    )

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = Prefs(this)
        buildUi()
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

    /** 文本框改动即自动保存，保证「真的存住、随时切换」 */
    private fun onChange(et: EditText, fn: () -> Unit) {
        et.addTextChangedListener(object : android.text.TextWatcher {
            override fun afterTextChanged(s: android.text.Editable?) { fn() }
            override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
            override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
        })
    }

    private fun section(title: String): TextView = TextView(this).apply {
        text = title; textSize = 17f; setTextColor(Color.rgb(216, 139, 176))
        setPadding(0, 36, 0, 8)
    }

    private fun buildUi() {
        val dp = resources.displayMetrics.density
        fun Int.dp() = (this * dp).toInt()

        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(24.dp(), 24.dp(), 24.dp(), 40.dp())
        }
        val scroll = ScrollView(this).apply { addView(content) }
        setContentView(scroll)

        content.addView(TextView(this).apply {
            text = "小雪 · 设置"; textSize = 24f; gravity = Gravity.CENTER
            setTextColor(Color.rgb(74, 59, 82)); setPadding(0, 0, 0, 12.dp())
        })

        // ---------- 好感度 ----------
        val affinity = PetService.instance?.view?.affinity ?: AffinityStore.get(this)
        content.addView(TextView(this).apply {
            text = affinity.summary(); textSize = 14f; gravity = Gravity.CENTER
            setTextColor(Color.DKGRAY); setPadding(0, 0, 0, 4.dp())
        })
        content.addView(Button(this).apply {
            text = "重置好感度"; textSize = 12f
            setOnClickListener {
                AlertDialog.Builder(this@SettingsActivity)
                    .setTitle("重置好感度？")
                    .setMessage("好感度、心情、互动次数全部清零，回到「初识」。她会当作一切重新开始。此操作不可撤销。")
                    .setPositiveButton("重置") { _, _ ->
                        affinity.reset()
                        Toast.makeText(this@SettingsActivity, "好感度已重置", Toast.LENGTH_SHORT).show()
                        recreate()
                    }
                    .setNegativeButton("取消", null).show()
            }
        })

        // ---------- 不透明度 ----------
        content.addView(section("不透明度"))
        val alphaLabel = TextView(this).apply {
            text = "${prefs.alpha}%"; textSize = 15f
        }
        val seek = SeekBar(this).apply {
            max = 80
            progress = prefs.alpha - 20
        }
        seek.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(sb: SeekBar?, p: Int, fromUser: Boolean) {
                val v = p + 20
                alphaLabel.text = "$v%"
                if (fromUser) send(PetService.A_ALPHA, v)
            }
            override fun onStartTrackingTouch(sb: SeekBar?) {}
            override fun onStopTrackingTouch(sb: SeekBar?) {}
        })
        content.addView(alphaLabel)
        content.addView(seek)

        // ---------- 尺寸 ----------
        content.addView(section("尺寸"))
        val sizeRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val sizeButtons = HashMap<String, Button>()
        fun refreshSizes() {
            for ((label, b) in sizeButtons)
                b.text = if (label == prefs.sizeLabel) "$label ✓" else label
        }
        for (label in listOf("小", "中", "大")) {
            val b = Button(this).apply {
                text = label
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                setOnClickListener { send(PetService.A_SIZE, label); refreshSizes() }
            }
            sizeButtons[label] = b
            sizeRow.addView(b)
        }
        refreshSizes()
        content.addView(sizeRow)

        // 大小滑杆：5%~60% 屏高，自由调节（预设按钮只是快捷档）
        val pctLabel = TextView(this).apply {
            text = "${prefs.sizePct}%"; textSize = 15f
        }
        val pctSeek = SeekBar(this).apply {
            max = 55
            progress = prefs.sizePct - 5
        }
        pctSeek.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(sb: SeekBar?, p: Int, fromUser: Boolean) {
                val v = p + 5
                pctLabel.text = "$v%"
                if (fromUser) send(PetService.A_SIZE_PCT, v)
            }
            override fun onStartTrackingTouch(sb: SeekBar?) {}
            override fun onStopTrackingTouch(sb: SeekBar?) {}
        })
        content.addView(pctLabel)
        content.addView(pctSeek)

        // ---------- 对话气泡位置 ----------
        content.addView(section("对话气泡位置"))
        val posRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val posButtons = HashMap<String, Button>()
        val posOptions = listOf("top" to "头上", "bottom" to "脚下", "left" to "左边", "right" to "右边")
        fun refreshPos() {
            for ((key, b) in posButtons)
                b.text = if (key == prefs.bubblePos) {
                    posOptions.first { it.first == key }.second + " ✓"
                } else posOptions.first { it.first == key }.second
        }
        for ((key, label) in posOptions) {
            val b = Button(this).apply {
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                setOnClickListener {
                    prefs.bubblePos = key
                    refreshPos()
                    Toast.makeText(this@SettingsActivity, "下次说话生效", Toast.LENGTH_SHORT).show()
                }
            }
            posButtons[key] = b
            posRow.addView(b)
        }
        refreshPos()
        content.addView(posRow)

        // ---------- 换装 ----------
        content.addView(section("换装"))
        val spinner = Spinner(this)
        spinner.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item,
            outfits.map { it.second })
        spinner.setSelection(outfits.indexOfFirst { it.first == prefs.outfit }.coerceAtLeast(0))
        spinner.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, v: android.view.View?, pos: Int, id: Long) {
                send(PetService.A_OUTFIT, outfits[pos].first)
            }
            override fun onNothingSelected(parent: AdapterView<*>?) {}
        }
        content.addView(spinner)

        // ---------- AI 对话 ----------
        content.addView(section("AI 对话（OpenAI 兼容接口）"))
        content.addView(Switch(this).apply {
            text = "启用 AI 对话（双击她提问 / 菜单进聊天页）"
            isChecked = prefs.llmEnabled
            setOnCheckedChangeListener { _, on -> prefs.llmEnabled = on }
        })

        val presets = listOf(
            Triple("自定义", "", ""),
            Triple("DeepSeek", "https://api.deepseek.com/v1", "deepseek-chat"),
            Triple("通义千问", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
            Triple("Kimi", "https://api.moonshot.cn/v1", "moonshot-v1-8k"),
            Triple("硅基流动", "https://api.siliconflow.cn/v1", "deepseek-ai/DeepSeek-V3"),
        )
        val presetSpinner = Spinner(this)
        presetSpinner.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item,
            presets.map { it.first })
        presetSpinner.setSelection(presets.indexOfFirst {
            it.second.isNotEmpty() && it.second == prefs.llmBaseUrl
        }.coerceAtLeast(0))
        content.addView(presetSpinner)

        fun field(hint: String, value: String): EditText = EditText(this).apply {
            this.hint = hint; setText(value); textSize = 14f; setSingleLine(true)
        }
        val etBase = field("Base URL，如 https://api.deepseek.com/v1", prefs.llmBaseUrl)
        val etKey = field("API Key", prefs.llmApiKey)
        val etModel = field("模型名，如 deepseek-chat", prefs.llmModel)
        content.addView(etBase); content.addView(etKey); content.addView(etModel)

        var presetFirst = true
        presetSpinner.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, v: android.view.View?, pos: Int, id: Long) {
                if (presetFirst) { presetFirst = false; return }
                val p = presets[pos]
                if (p.second.isNotEmpty()) { etBase.setText(p.second); etModel.setText(p.third) }
            }
            override fun onNothingSelected(parent: AdapterView<*>?) {}
        }

        fun saveAi() {
            prefs.llmBaseUrl = etBase.text.toString().trim()
            prefs.llmApiKey = etKey.text.toString().trim()
            prefs.llmModel = etModel.text.toString().trim()
        }
        val aiBtnRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        aiBtnRow.addView(Button(this).apply {
            text = "保存 AI 配置"
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            setOnClickListener { saveAi(); Toast.makeText(this@SettingsActivity, "已保存", Toast.LENGTH_SHORT).show() }
        })
        aiBtnRow.addView(Button(this).apply {
            text = "测试连接"
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            setOnClickListener {
                saveAi(); text = "测试中…"; isEnabled = false
                val btn = this
                Thread({
                    val err = LlmClient(Prefs(this@SettingsActivity)).testConnection()
                    runOnUiThread {
                        btn.text = "测试连接"; btn.isEnabled = true
                        Toast.makeText(this@SettingsActivity,
                            if (err == null) "连接成功，她能回话了！" else "失败：$err",
                            Toast.LENGTH_LONG).show()
                    }
                }, "llm-test").start()
            }
        })
        content.addView(aiBtnRow)
        // 改动即存：三个 AI 字段与预设切换（setText 同样触发）都会立即持久化
        onChange(etBase) { saveAi() }; onChange(etKey) { saveAi() }; onChange(etModel) { saveAi() }

        // ---------- 已保存方案：点一下切换，长按删除 ----------
        content.addView(section("已保存方案"))
        val chips = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        content.addView(HorizontalScrollView(this).apply {
            addView(chips); isHorizontalScrollBarEnabled = false
        })

        fun refreshChips() {
            chips.removeAllViews()
            val list = prefs.aiSchemes()
            if (list.isEmpty()) {
                chips.addView(TextView(this).apply {
                    text = "还没有存方案：填好上面配置后点「存为方案」"
                    textSize = 13f; setTextColor(Color.GRAY)
                })
                return
            }
            val curBase = etBase.text.toString().trim()
            val curModel = etModel.text.toString().trim()
            for (s in list) {
                val active = s.baseUrl == curBase && s.model == curModel && s.apiKey == etKey.text.toString().trim()
                chips.addView(TextView(this).apply {
                    text = s.name; textSize = 14f
                    setPadding(16.dp(), 8.dp(), 16.dp(), 8.dp())
                    setTextColor(if (active) Color.WHITE else Color.rgb(194, 87, 139))
                    background = GradientDrawable().apply {
                        cornerRadius = 18.dp().toFloat()
                        setColor(if (active) Color.rgb(244, 143, 177) else Color.rgb(248, 232, 240))
                    }
                    layoutParams = LinearLayout.LayoutParams(
                        ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT
                    ).apply { marginEnd = 8.dp() }
                    setOnClickListener {
                        etBase.setText(s.baseUrl); etKey.setText(s.apiKey); etModel.setText(s.model)
                        Toast.makeText(this@SettingsActivity, "已切换到「${s.name}」", Toast.LENGTH_SHORT).show()
                        refreshChips()
                    }
                    setOnLongClickListener {
                        AlertDialog.Builder(this@SettingsActivity)
                            .setTitle("删除方案「${s.name}」？")
                            .setPositiveButton("删除") { _, _ ->
                                prefs.setAiSchemes(prefs.aiSchemes().filterNot { it.name == s.name })
                                refreshChips()
                            }
                            .setNegativeButton("取消", null).show()
                        true
                    }
                })
            }
        }
        refreshChips()

        content.addView(Button(this).apply {
            text = "把当前配置存为方案"
            setOnClickListener {
                val et = EditText(this@SettingsActivity).apply { hint = "方案名，如：DeepSeek-日常" }
                AlertDialog.Builder(this@SettingsActivity).setTitle("保存为方案").setView(et)
                    .setPositiveButton("保存") { _, _ ->
                        val name = et.text.toString().trim()
                        if (name.isNotEmpty()) {
                            val list = prefs.aiSchemes().filterNot { it.name == name } +
                                AiScheme(name, etBase.text.toString().trim(),
                                    etKey.text.toString().trim(), etModel.text.toString().trim())
                            prefs.setAiSchemes(list)
                            refreshChips()
                            Toast.makeText(this@SettingsActivity, "已保存方案「$name」", Toast.LENGTH_SHORT).show()
                        }
                    }
                    .setNegativeButton("取消", null).show()
            }
        })

        // ---------- 记忆系统 ----------
        content.addView(section("记忆系统"))
        content.addView(Switch(this).apply {
            text = "启用长期记忆（自动整理 + 提问时召回）"
            isChecked = prefs.memoryEnabled
            setOnCheckedChangeListener { _, on -> prefs.memoryEnabled = on }
        })
        val etSummary = field("每几轮对话自动整理成长期记忆（默认 8）", prefs.summaryEvery.toString())
        val etRecall = field("每次提问召回几条相关记忆（默认 3）", prefs.recallK.toString())
        etSummary.inputType = android.text.InputType.TYPE_CLASS_NUMBER
        etRecall.inputType = android.text.InputType.TYPE_CLASS_NUMBER
        content.addView(etSummary); content.addView(etRecall)
        onChange(etSummary) { etSummary.text.toString().toIntOrNull()?.let { prefs.summaryEvery = it.coerceIn(2, 50) } }
        onChange(etRecall) { etRecall.text.toString().toIntOrNull()?.let { prefs.recallK = it.coerceIn(1, 10) } }
        content.addView(Button(this).apply {
            text = "保存记忆参数"
            setOnClickListener {
                prefs.summaryEvery = etSummary.text.toString().toIntOrNull()?.coerceIn(2, 50) ?: 8
                prefs.recallK = etRecall.text.toString().toIntOrNull()?.coerceIn(1, 10) ?: 3
                Toast.makeText(this@SettingsActivity, "已保存", Toast.LENGTH_SHORT).show()
            }
        })
        content.addView(Switch(this).apply {
            text = "语义召回（Embedding，可选；不开则用关键词召回）"
            isChecked = prefs.embEnabled
            setOnCheckedChangeListener { _, on -> prefs.embEnabled = on }
        })
        val etEmbBase = field("Embedding Base URL（如硅基流动 https://api.siliconflow.cn/v1）", prefs.embBaseUrl)
        val etEmbKey = field("Embedding API Key", prefs.embApiKey)
        val etEmbModel = field("Embedding 模型（如 BAAI/bge-m3）", prefs.embModel)
        content.addView(etEmbBase); content.addView(etEmbKey); content.addView(etEmbModel)
        fun saveEmb() {
            prefs.embBaseUrl = etEmbBase.text.toString().trim()
            prefs.embApiKey = etEmbKey.text.toString().trim()
            prefs.embModel = etEmbModel.text.toString().trim()
        }
        onChange(etEmbBase) { saveEmb() }; onChange(etEmbKey) { saveEmb() }; onChange(etEmbModel) { saveEmb() }
        content.addView(Button(this).apply {
            text = "保存 Embedding 配置"
            setOnClickListener {
                prefs.embBaseUrl = etEmbBase.text.toString().trim()
                prefs.embApiKey = etEmbKey.text.toString().trim()
                prefs.embModel = etEmbModel.text.toString().trim()
                Toast.makeText(this@SettingsActivity, "已保存", Toast.LENGTH_SHORT).show()
            }
        })
        content.addView(Button(this).apply {
            text = "记忆管理（查看 / 手动记一条 / 清空）"
            setOnClickListener { startActivity(Intent(this@SettingsActivity, MemoryActivity::class.java)) }
        })

        // ---------- 开关 ----------
        content.addView(section("行为"))
        content.addView(Switch(this).apply {
            text = "让她说话（Breeze 音色，离线自动用系统语音）"
            isChecked = prefs.voiceEnabled
            setOnCheckedChangeListener { _, on -> send(PetService.A_VOICE, on) }
        })
        content.addView(Switch(this).apply {
            text = "整点报时"
            isChecked = prefs.chimeEnabled
            setOnCheckedChangeListener { _, on -> send(PetService.A_CHIME, on) }
        })

        // ---------- 说明 ----------
        content.addView(TextView(this).apply {
            text = "\n小提示：回到桌面长按她可以打开快捷菜单；拖动换位置，双击她会很开心。"
            textSize = 13f; setTextColor(Color.GRAY); setPadding(0, 32.dp(), 0, 0)
        })
    }
}
