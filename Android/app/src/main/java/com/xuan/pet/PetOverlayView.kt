package com.xuan.pet

import android.content.Context
import android.graphics.*
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.Handler
import android.os.Looper
import android.util.TypedValue
import android.view.GestureDetector
import android.view.MotionEvent
import android.view.View
import kotlin.math.*

/** 桌宠悬浮视图 —— 整合渲染、状态机、互动、气泡、粒子（desktop_pet.py 直译） */
class PetOverlayView(context: Context) : View(context) {

    interface Host {
        fun windowMoveBy(dx: Int, dy: Int)
        fun windowPos(): Pair<Int, Int>
        fun screenBounds(): Rect
        fun openMenu()
        fun openQuickAsk()
        fun hidePet()
        fun quit()
    }

    lateinit var host: Host

    val prefs = Prefs(context)
    val tts = TtsEngine(context)
    val affinity = AffinityStore.get(context)
    val tools = DesktopTools(context)

    private var outfit = prefs.outfit
    private var targetHeight = 0
    private var rig: RigRenderer? = null
    private var petW = 0; private var petH = 0
    // 顶部只留极小边距：气泡改为显示时动态扩窗，宠物本体才能拖到贴住屏幕顶
    private val padTop: Int; private val padSide = 14; private val padBottom = 20

    // 气泡占用的窗口外扩量（上/下/左/右随气泡位置变化），气泡消失后归零
    private var extraL = 0; private var extraT = 0; private var extraR = 0; private var extraB = 0

    private val handler = Handler(Looper.getMainLooper())

    // 动作素材缓存必须先于 init 声明：init 里的 sizeChanged() 会调用 flatCache.clear()
    private val flatCache = HashMap<String, Bitmap>()

    // ---------- 陀螺仪：感知手机晃动 ----------
    private val sensorMgr = context.getSystemService(Context.SENSOR_SERVICE) as SensorManager
    private var shakeCount = 0
    private var shakeResetAt = 0L
    private var lastShakeAt = 0L

    private val shakeListener = object : SensorEventListener {
        override fun onSensorChanged(e: SensorEvent) {
            if (e.sensor.type != Sensor.TYPE_ACCELEROMETER) return
            val v = e.values
            val g = sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
            val now = System.currentTimeMillis()
            // 加速度偏离重力 4.5 m/s² 以上记一次震动
            if (abs(g - SensorManager.GRAVITY_EARTH) < 4.5f) return
            if (now > shakeResetAt) shakeCount = 0   // 距上次震动太久，重新计数
            shakeResetAt = now + 600
            if (++shakeCount < 3) return             // 600ms 内连续 3 次才算「晃动」，过滤走路等单次颠簸
            shakeCount = 0
            if (now - lastShakeAt < 5000) return     // 冷却 5s，避免持续晃动时连刷台词
            lastShakeAt = now
            onShake()
        }
        override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {}
    }

    /** 被晃到：心情差会恼火，平时晕乎乎地抱怨 */
    private fun onShake() {
        lastInteract = System.currentTimeMillis()
        if (affinity.moodBand() <= -1) {
            setState("angry", 3.2f)
            say(Lines.pick("annoyed") ?: "别晃啦！我都晕了！")
        } else {
            setState("confused", 3.2f)
            say(Lines.pick("shaken") ?: "哇啊！头好晕……手机拿稳一点啦！")
        }
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        // 部分设备无加速度计，getDefaultSensor 返回 null 时跳过
        sensorMgr.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)?.let {
            sensorMgr.registerListener(shakeListener, it, SensorManager.SENSOR_DELAY_GAME)
        }
    }

    override fun onDetachedFromWindow() {
        sensorMgr.unregisterListener(shakeListener)
        super.onDetachedFromWindow()
    }

    init {
        setWillNotDraw(false)
        setLayerType(LAYER_TYPE_HARDWARE, null)
        alpha = prefs.alpha / 100f
        val dm = context.resources.displayMetrics
        padTop = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, 6f, dm).toInt()
        sizeChanged()
    }

    /** 设置不透明度（20~100），实时生效并持久化 */
    fun setAlphaPercent(p: Int) {
        val v = p.coerceIn(20, 100)
        prefs.alpha = v
        alpha = v / 100f
    }

    fun sizeLabel() = prefs.sizeLabel
    fun sizeFraction(): Float = prefs.sizePct / 100f

    fun sizeChanged() {
        val h = context.resources.displayMetrics.heightPixels
        targetHeight = (h * sizeFraction()).toInt().coerceAtLeast(150)
        rig = RigRenderer(context.assets, targetHeight)
        flatCache.clear()   // 动作图按 targetHeight 缩放缓存，改尺寸必须清掉
        val (w, hh) = rig!!.measure(outfit)
        petW = w; petH = hh
        invalidate()
    }

    /** 滑杆自由调参（5~60%屏高），改完重测窗口并把位置钳回屏内 */
    fun setSizePercent(pct: Int) {
        val v = pct.coerceIn(5, 60)
        prefs.sizePct = v
        prefs.sizeLabel = "自定义"
        sizeChanged()
        requestLayout()
        host.windowMoveBy(0, 0)
    }

    fun currentOutfit() = outfit

    // ---------- 状态 ----------
    private var state = "idle"
    private var rigAction: String? = null
    private var reactUntil = 0L
    private var phase = 0
    private var facing = 1
    private var walkDir = 1
    private var walkFrame = 0
    private var patCount = 0
    private var lastPatTime = 0L
    private var bodyTapCount = 0
    private var lastBodyTapTime = 0L
    private var lastInteract = System.currentTimeMillis()
    private var lastPeriod: String? = null
    private var lastTier = affinity.tier()
    private var lastBand = affinity.moodBand()
    private var nextBlink = System.currentTimeMillis() + 2500
    private var blinkUntil = 0L
    private var lastParticle = 0L
    private var lastHour = java.util.Calendar.getInstance().get(java.util.Calendar.HOUR_OF_DAY)
    private var lastRemind = 0L

    // ---------- 气泡 ----------
    private var bubbleText: String? = null
    private var bubbleUntil = 0L

    // ---------- 粒子 ----------
    private data class Pt(val kind: String, var x: Float, var y: Float,
                          var vx: Float, var vy: Float, var life: Float, val size: Float)
    private val particles = ArrayList<Pt>()

    private fun flatBitmap(name: String): Bitmap? {
        val key = "$outfit|$name|$facing"
        flatCache[key]?.let { return it }
        // uniform 的动作图在 assets 根目录（idle.png / happy.png …），其余 6 套在 outfits/<outfit>/
        val path = if (outfit == "uniform") "$name.png" else "outfits/$outfit/$name.png"
        val bmp = runCatching { BitmapFactory.decodeStream(context.assets.open(path)) }.getOrNull()
            ?: runCatching { BitmapFactory.decodeStream(context.assets.open("$name.png")) }.getOrNull()
        if (bmp == null) return null
        val h = targetHeight
        val w = (bmp.width.toFloat() * h / bmp.height).toInt().coerceAtLeast(1)
        var scaled = Bitmap.createScaledBitmap(bmp, w, h, true)
        if (facing < 0) {
            val m = Matrix().apply { preScale(-1f, 1f) }
            scaled = Bitmap.createBitmap(scaled, 0, 0, scaled.width, scaled.height, m, true)
        }
        flatCache[key] = scaled
        return scaled
    }

    private fun hasArt(name: String) = flatBitmap(name) != null

    fun clearCaches() { flatCache.clear(); rig?.clearCache() }

    // ---------- 测量 ----------
    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        // 必须与 windowSize() 完全一致（含气泡外扩量）：测量、窗口 lp、位置钳制、绘制四方
        // 任意一方不一致，渲染表面就会按小尺寸分配，本体/气泡超出部分被窗口边界裁掉
        setMeasuredDimension(petW + padSide * 2 + extraL + extraR,
            petH + padTop + padBottom + extraT + extraB)
    }

    fun petDims() = petW to petH

    /** 悬浮窗口实际尺寸（含气泡外扩与边距），供定位与边界钳制使用 */
    fun windowSize(): Pair<Int, Int> =
        (petW + padSide * 2 + extraL + extraR) to (petH + padTop + padBottom + extraT + extraB)

    /** 顶部气泡外扩高度：钳制时允许窗口顶部负偏移，宠物本体才能贴到屏幕顶 */
    fun topPad(): Int = padTop + extraT

    /** 左侧气泡外扩宽度：气泡在左侧时窗口允许负 x 偏移 */
    fun leftPad(): Int = padSide + extraL

    /** 状态切换后按实际素材调整窗口：flat 动作图（如趴着的横图）宽高比与站立骨架不同，不重测会裁切 */
    private fun fitWindowToState() {
        val r = rig
        val useRig = (state == "idle" || rigAction != null) && r != null && r.available(outfit)
        if (useRig) {
            val (w, h) = r!!.measure(outfit)
            petW = w; petH = h
        } else {
            val bmp = flatBitmap(stateFlatName()) ?: flatBitmap("idle")
            if (bmp != null) { petW = bmp.width; petH = bmp.height }
        }
        requestLayout()
        // 窗口尺寸变了（如趴下的横图更宽），位置必须重新钳回屏内，否则本体超出屏幕被裁
        host.windowMoveBy(0, 0)
    }

    // ---------- 绘制 ----------
    private val bmpPaint = Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG)

    override fun onDraw(canvas: Canvas) {
        val r = rig ?: return
        val ox = padSide + extraL
        val oy = padTop + extraT

        val eff = rigAction ?: state
        val useRig = (state == "idle" || rigAction != null) && r.available(outfit)

        if (useRig) {
            val p = buildParams(eff)
            r.draw(canvas, outfit, facing, ox, oy, p)
        } else {
            val name = stateFlatName()
            val bmp = flatBitmap(name) ?: flatBitmap("idle")
            if (bmp != null) {
                val dy = if (state in setOf("sleep", "read", "lie")) sin(phase * 0.18).toInt() * 2 else 0
                val x = ox + (petW - bmp.width) / 2
                val y = oy + (petH - bmp.height) + dy
                canvas.drawBitmap(bmp, x.toFloat(), y.toFloat(), bmpPaint)
            }
        }

        drawParticles(canvas)
        drawBubble(canvas)
    }

    private fun buildParams(eff: String): RigRenderer.Params {
        val t = phase * 0.055f
        val speaking = tts.speaking
        val (adx, ady, atilt, holdBlink) = actionMotion(eff, t)
        val blink = holdBlink > 0f || (blinkUntil > 0 && System.currentTimeMillis() < blinkUntil)
        return RigRenderer.Params(
            breath = sin(t),
            tilt = 3.2f * sin(t * 0.55f) + atilt + (if (speaking) 1.6f * sin(t * 2.7f) else 0f),
            dx = 2.2f * sin(t * 0.75f) + adx,
            dy = 1.4f * sin(t * 1.15f) + ady,
            mouth = if (speaking) tts.currentLevel() else 0f,
            blink = blink,
        )
    }

    private fun actionMotion(kind: String, t: Float): FloatArray {
        val s = sin(t)
        return when (kind) {
            "happy" -> floatArrayOf(0f, -abs(sin(t * 2.6f)) * 24, 4f * sin(t * 2.6f), 0f)
            "heart" -> floatArrayOf(0f, -abs(sin(t * 1.8f)) * 16, 3f * sin(t * 1.8f), 0f)
            "shy" -> floatArrayOf(sin(t * 5f) * 9, 0f, -5f, 0f)
            "angry" -> floatArrayOf(0f, -abs(sin(t * 4.6f)) * 14, 6f * sin(t * 4.6f), 0f)
            "cry" -> floatArrayOf(sin(t * 6.5f) * 4, abs(sin(t * 3f)) * 2.5f, -2.5f, 0f)
            "eat" -> floatArrayOf(0f, sin(t * 1.9f) * 6, 3f * sin(t * 1.3f), 0f)
            "giggle" -> floatArrayOf(sin(t * 4.2f) * 6, 0f, -4f, 0f)
            "confused" -> floatArrayOf(0f, 0f, 9f * sin(t * 0.6f), 0f)
            "wave" -> floatArrayOf(5f * sin(t * 1.2f), 0f, 8f * sin(t * 1.2f) + 3f, 0f)
            "walk" -> floatArrayOf(6f * sin(t * 3f), -abs(sin(t * 3f)) * 5f, 0f, 0f)
            "read", "lie" -> floatArrayOf(0f, sin(t * 0.5f) * 3.5f, 3f * sin(t * 0.4f), 0f)
            "sleep" -> floatArrayOf(0f, sin(t * 0.4f) * 2.5f, 0f, 1f)
            else -> floatArrayOf(0f, 0f, 0f, 0f)
        }
    }

    private fun stateFlatName(): String = when (state) {
        "sleep" -> "sleepy"
        "walk" -> if (walkFrame == 0) "walk" else "walk2"
        else -> state
    }

    // ---------- 粒子 ----------
    private fun spawnParticle(kind: String) {
        val cx = width / 2f
        val base = (padTop + extraT).toFloat()
        particles += when (kind) {
            "heart" -> Pt("heart", cx + (Math.random().toFloat() - 0.5f) * 60,
                base + petH * 0.30f, (Math.random().toFloat() - 0.5f),
                -(0.9f + Math.random().toFloat() * 0.7f), 1f, 5f + Math.random().toFloat() * 4f)
            "z" -> Pt("z", cx + Math.random().toFloat() * 24, base + petH * 0.22f,
                0.2f + Math.random().toFloat() * 0.3f, -(0.5f + Math.random().toFloat() * 0.3f), 1f,
                12f + Math.random().toFloat() * 6f)
            else -> Pt("note", cx + (Math.random().toFloat() - 0.3f) * 46, base + petH * 0.26f,
                0.2f + Math.random().toFloat() * 0.7f, -(0.6f + Math.random().toFloat() * 0.4f), 1f,
                10f + Math.random().toFloat() * 5f)
        }
    }

    private val heartPath = Path().apply {
        moveTo(0f, 0.9f); cubicTo(-1.1f, 0.1f, -0.7f, -0.7f, 0f, -0.1f)
        cubicTo(0.7f, -0.7f, 1.1f, 0.1f, 0f, 0.9f)
    }
    private val heartPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }

    private fun drawParticles(canvas: Canvas) {
        for (pt in particles) {
            val a = (255 * pt.life).toInt().coerceIn(0, 255)
            when (pt.kind) {
                "heart" -> {
                    canvas.save()
                    canvas.translate(pt.x, pt.y)
                    canvas.scale(pt.size, pt.size)
                    heartPaint.color = Color.argb(a, 255, 110, 155)
                    canvas.drawPath(heartPath, heartPaint)
                    canvas.restore()
                }
                else -> {
                    val p = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                        color = if (pt.kind == "z") Color.argb(a, 130, 140, 210) else Color.argb(a, 180, 120, 200)
                        textSize = pt.size; typeface = Typeface.DEFAULT_BOLD
                    }
                    canvas.drawText(if (pt.kind == "z") "Z" else "♪", pt.x, pt.y, p)
                }
            }
        }
    }

    // ---------- 气泡 ----------
    // 预计算的气泡内容（say 时测量一次，drawBubble 直接用）
    private var bubbleLines: List<String> = emptyList()
    private var bubbleW = 0f; private var bubbleH = 0f
    // 实际生效的气泡朝向：贴边放不下时会翻转到对侧，绘制必须用它而不是 prefs
    private var bubblePosEff = "top"

    fun say(text: String, ms: Int = 4000, voice: Boolean = true) {
        if (text.isEmpty()) return
        bubbleText = text
        bubbleUntil = System.currentTimeMillis() + ms
        layoutBubble(text)
        if (voice && prefs.voiceEnabled) tts.speak(text)
        invalidate()
    }

    /** 按气泡位置（上/下/左/右）计算尺寸并外扩窗口；窗口左上角是锚点，
     *  外扩上/左时需反向平移窗口，宠物本体才不会跳动；
     *  当前朝向贴边放不下（气泡会被屏幕裁掉）时自动翻转到对侧 */
    private fun layoutBubble(text: String) {
        val oldL = extraL; val oldT = extraT; val oldR = extraR; val oldB = extraB
        extraL = 0; extraT = 0; extraR = 0; extraB = 0

        val screen = host.screenBounds()
        val fm = textPaint.fontMetrics
        val pad = 16f
        val baseW = petW + padSide * 2
        // 气泡宽度上限：保证「本体宽 + 气泡外扩」不超屏宽，否则窗口比屏幕还宽，气泡必然被裁
        val maxTextW = minOf(screen.width() * 0.55f,
            screen.width() - baseW - padSide * 2 - 24f).coerceAtLeast(180f)
        bubbleLines = wrapLines(text, maxTextW)
        val textH = (fm.descent - fm.ascent) * bubbleLines.size + (bubbleLines.size - 1) * 6f
        var maxW = 0f
        for (l in bubbleLines) maxW = maxOf(maxW, textPaint.measureText(l))
        bubbleW = maxW + pad * 2
        bubbleH = textH + pad * 2

        // 本体在屏幕中的当前位置（窗口尚未按新气泡外扩），用于判断朝向放不放得下
        val (wx, wy) = host.windowPos()
        val bodyTop = wy + padTop + oldT; val bodyBottom = bodyTop + petH
        val bodyLeft = wx + padSide + oldL; val bodyRight = bodyLeft + petW
        val margin = 26f
        var pos = prefs.bubblePos
        when (pos) {
            "top" -> if (bodyTop - bubbleH - margin < 0 &&
                bodyBottom + bubbleH + margin < screen.height()) pos = "bottom"
            "bottom" -> if (bodyBottom + bubbleH + margin > screen.height() &&
                bodyTop - bubbleH - margin >= 0) pos = "top"
            "left" -> if (bodyLeft - bubbleW - margin < 0 &&
                bodyRight + bubbleW + margin < screen.width()) pos = "right"
            "right" -> if (bodyRight + bubbleW + margin > screen.width() &&
                bodyLeft - bubbleW - margin >= 0) pos = "left"
        }
        bubblePosEff = pos

        when (pos) {
            "left" -> extraL = bubbleW.toInt() + 10
            "right" -> extraR = bubbleW.toInt() + 10
            "bottom" -> extraB = bubbleH.toInt() + 10
            else -> extraT = bubbleH.toInt() + 10
        }
        // 气泡在宠物正上方/正下方居中时，比窗口宽的部分左右均摊外扩
        if (pos != "left" && pos != "right" && bubbleW > baseW) {
            val d = ((bubbleW - baseW) / 2f).toInt() + 6
            extraL = d; extraR = d
        }
        if (pos == "left" || pos == "right") {
            val baseH = petH + padTop + padBottom
            if (bubbleH > baseH) {
                val d = ((bubbleH - baseH) / 2f).toInt() + 6
                extraT = d; extraB = d
            }
        }
        if (oldL != extraL || oldT != extraT || oldR != extraR || oldB != extraB) {
            host.windowMoveBy(oldL - extraL, oldT - extraT)
            requestLayout()
        }
    }

    private val bubblePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.argb(238, 255, 255, 255)
        style = Paint.Style.FILL
    }
    private val bubbleStroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.rgb(216, 139, 176); style = Paint.Style.STROKE; strokeWidth = 3f
    }
    private val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.rgb(74, 59, 82); textSize = 30f
        typeface = Typeface.create("sans-serif", Typeface.NORMAL)
    }

    /** 按可用宽度逐字折行，避免长台词撑爆气泡 */
    private fun wrapLines(text: String, maxW: Float): List<String> {
        val out = ArrayList<String>()
        for (raw in text.split("\n")) {
            var line = ""
            for (ch in raw) {
                if (line.isNotEmpty() && textPaint.measureText(line + ch) > maxW) {
                    out.add(line); line = ch.toString()
                } else line += ch
            }
            out.add(line)
        }
        return out
    }

    private fun drawBubble(canvas: Canvas) {
        if (bubbleText == null || bubbleLines.isEmpty()) return
        if (System.currentTimeMillis() > bubbleUntil) return   // 过期收缩在 tick() 里做，不在绘制中改窗口
        val fm = textPaint.fontMetrics
        val pad = 16f
        // 宠物本体在视图内的区域
        val px0 = padSide + extraL; val py0 = padTop + extraT
        val px1 = px0 + petW; val py1 = py0 + petH
        var bx: Float; var by: Float
        when (bubblePosEff) {
            "bottom" -> { by = py1 + 8f; bx = px0 + petW / 2f - bubbleW / 2f }
            "left" -> { bx = 6f; by = py0 + petH / 2f - bubbleH / 2f }
            "right" -> { bx = px1 + 8f; by = py0 + petH / 2f - bubbleH / 2f }
            else -> { by = 6f; bx = px0 + petW / 2f - bubbleW / 2f }
        }
        bx = bx.coerceIn(4f, (width - bubbleW - 4f).coerceAtLeast(4f))
        by = by.coerceIn(4f, (height - bubbleH - 4f).coerceAtLeast(4f))
        val rect = RectF(bx, by, bx + bubbleW, by + bubbleH)
        canvas.drawRoundRect(rect, 14f, 14f, bubblePaint)
        canvas.drawRoundRect(rect, 14f, 14f, bubbleStroke)
        var ty = by + pad - fm.ascent
        for (l in bubbleLines) {
            canvas.drawText(l, bx + pad, ty, textPaint)
            ty += fm.descent - fm.ascent + 6f
        }
    }

    // ---------- 主循环 ----------
    private val frameRunnable = object : Runnable {
        override fun run() {
            tick()
            postDelayed(this, 55)
        }
    }
    private val brainRunnable = object : Runnable {
        override fun run() { brain(); postDelayed(this, 5000) }
    }
    private val greetRunnable = object : Runnable {
        override fun run() { checkGreeting(); postDelayed(this, 60000) }
    }
    private val toolsRunnable = object : Runnable {
        override fun run() { tickTools(); postDelayed(this, 1000) }
    }

    fun start() {
        handler.removeCallbacksAndMessages(null)
        phase = 0
        lastInteract = System.currentTimeMillis()
        post(frameRunnable); postDelayed(brainRunnable, 5000)
        postDelayed(greetRunnable, 1000); postDelayed(toolsRunnable, 1000)
        // 启动问候
        lastPeriod = Lines.periodOf(java.util.Calendar.getInstance().get(java.util.Calendar.HOUR_OF_DAY))
        setState("wave", 2.8f)
        say(Lines.pick("startup") ?: "", 5000)
    }

    fun stop() {
        handler.removeCallbacksAndMessages(null)
        tts.stop()
    }

    private fun tick() {
        phase++
        val now = System.currentTimeMillis()

        // 气泡过期：在帧回调里收缩窗口（不能在 onDraw 中改窗口布局，会和绘制抢时序导致画面残缺）
        if (bubbleText != null && now > bubbleUntil) {
            bubbleText = null
            if (extraL != 0 || extraT != 0 || extraR != 0 || extraB != 0) {
                val dl = extraL; val dt = extraT
                extraL = 0; extraT = 0; extraR = 0; extraB = 0
                bubbleLines = emptyList()
                host.windowMoveBy(dl, dt)   // 收窗时窗口贴着本体扩的方向退回，本体保持不动
                requestLayout()
            }
            invalidate()
        }

        if (state == "walk") {
            if (phase % 3 == 0) walkFrame = walkFrame xor 1
            val speed = maxOf(6, (petW * 0.02).toInt())
            host.windowMoveBy(walkDir * speed, 0)
        }
        if (state == "sleep" && now - lastParticle > 1100) { spawnParticle("z"); lastParticle = now }
        val eff = rigAction ?: state
        if (eff in setOf("happy", "heart") && now - lastParticle > 280) { spawnParticle("heart"); lastParticle = now }
        if (tts.speaking && now - lastParticle > 700) { spawnParticle("note"); lastParticle = now }

        if (state == "idle" && rigAction == null) {
            if (blinkUntil > 0 && now > blinkUntil) {
                blinkUntil = 0
                nextBlink = now + 2500 + (Math.random() * 2500).toLong()
            } else if (blinkUntil == 0L && now > nextBlink) {
                blinkUntil = now + 120
            }
        }

        val it = particles.iterator()
        while (it.hasNext()) {
            val p = it.next()
            p.x += p.vx; p.y += p.vy; p.life -= 0.03f
            if (p.life <= 0) it.remove()
        }

        if (rigAction != null && now > reactUntil) setState("idle")
        if (state !in setOf("idle", "walk", "sleep") && now > reactUntil) setState("idle")
        if (now - lastPatTime > 8000) patCount = 0

        invalidate()
    }

    fun setState(newState: String, duration: Float = 0f) {
        state = newState
        walkFrame = 0
        blinkUntil = 0
        rigAction = null
        val r = rig
        if (newState == "idle") {
            // rig 模式
        } else if (newState == "walk") {
            if (r == null || !hasArt("walk")) {
                if (r != null && r.available(outfit)) rigAction = "walk"
            }
        } else if (hasArt(stateFlatName())) {
            // 用专属动作图
        } else if (r != null && r.available(outfit)) {
            rigAction = newState
            reactUntil = System.currentTimeMillis() + maxOf(duration, 1.8f).toLong() * 1000
        }
        if (duration > 0) reactUntil = System.currentTimeMillis() + (duration * 1000).toLong()
        fitWindowToState()
        invalidate()
    }

    // ---------- 行为脑 ----------

    // 自动台词闸门：间隔 40s + 随机 0~40s；摸头/双击/聊天等互动触发的台词不受限
    private var nextAutoTalk = 0L
    private fun autoTalk(text: String, ms: Int) {
        val now = System.currentTimeMillis()
        if (now < nextAutoTalk) return
        nextAutoTalk = now + 40_000 + (Math.random() * 40_000).toLong()
        say(text, ms)
    }

    private data class ActionEntry(val key: String, val weight: Int, val lineKey: String?, val dur: Float)
    private val actionPool = listOf(
        ActionEntry("murmur", 20, "idle", 0f),
        ActionEntry("none", 12, null, 0f),
        ActionEntry("walk", 14, "walk", 0f),
        ActionEntry("eat", 8, "eat", 5f),
        ActionEntry("read", 8, "read", 10f),
        ActionEntry("lie", 8, "lie", 10f),
        ActionEntry("giggle", 8, "giggle", 2.8f),
        ActionEntry("confused", 8, "confused", 3.2f),
        ActionEntry("heart", 6, "heart", 3.2f),
        ActionEntry("angry", 4, "angry", 3.2f),
        ActionEntry("cry", 4, "cry", 3.6f),
    )

    private fun brain() {
        affinity.tickCompanion()
        affinity.decayMood()
        val t = affinity.tier()
        if (t != lastTier) {
            lastTier = t
            say(Lines.pick("affinity_up") ?: "", 4500)
        }
        // 心情跨档：变差就委屈/生气，变好就开心
        val band = affinity.moodBand()
        if (band != lastBand) {
            lastBand = band
            when {
                band <= -2 -> { setState("angry", 3.2f); say(Lines.pick("mood_down") ?: "", 4200) }
                band == -1 -> { setState("cry", 3.0f); say(Lines.pick("mood_down") ?: "", 4200) }
                band >= 2 -> { setState("heart", 3.0f); say(Lines.pick("mood_up") ?: "", 4200) }
                band == 1 -> setState("happy", 2.2f)
            }
        }
        if (state != "idle" || rigAction != null) return
        val now = System.currentTimeMillis()
        if (now - lastInteract > 120_000) {
            setState("sleep")
            val hour = java.util.Calendar.getInstance().get(java.util.Calendar.HOUR_OF_DAY)
            if ((hour >= 23 || hour < 5) && Math.random() < 0.5)
                say(Lines.pick("goodnight") ?: "", 5000)
            else say(Lines.pick("sleepy") ?: "", 5000)
            return
        }
        val total = actionPool.sumOf { it.weight }
        var rnd = (Math.random() * total).toInt()
        var pick: ActionEntry? = null
        for (e in actionPool) { rnd -= e.weight; if (rnd < 0) { pick = e; break } }
        val e = pick ?: return
        when (e.key) {
            "none" -> return
            "murmur" -> autoTalk(Lines.idleFor(affinity.tier(), affinity.moodBand()), 4200)
            "walk" -> startWalk()
            else -> {
                setState(e.key, e.dur)
                if (e.lineKey != null && Math.random() < 0.85) autoTalk(Lines.pick(e.lineKey) ?: "", 4000)
            }
        }
    }

    private fun startWalk() {
        walkDir = if (Math.random() < 0.5) -1 else 1
        facing = walkDir
        setState("walk")
        if (Math.random() < 0.5) autoTalk(Lines.pick("walk") ?: "", 3000)
        handler.postDelayed({ if (state == "walk") setState("idle") }, (1200 + Math.random() * 1600).toLong())
    }

    private fun checkGreeting() {
        val period = Lines.periodOf(java.util.Calendar.getInstance().get(java.util.Calendar.HOUR_OF_DAY))
        if (lastPeriod == null) { lastPeriod = period; return }
        if (period != lastPeriod) {
            lastPeriod = period
            say(Lines.pick(period) ?: "", 5000)
        }
    }

    private fun tickTools() {
        val cal = java.util.Calendar.getInstance()
        val hour = cal.get(java.util.Calendar.HOUR_OF_DAY)
        if (hour != lastHour) {
            lastHour = hour
            if (prefs.chimeEnabled) {
                val line = Lines.format("chime", "hour" to hour) ?: ""
                say(line, 5000)
            }
        }
        if (tools.pomodoro.done()) {
            tools.pomodoro.stop()
            setState("happy", 2.5f)
            affinity.add(3)
            affinity.bumpMood(8)
            say(Lines.pick("pomodoro_done") ?: "", 6000)
        }
    }

    // ---------- 触屏互动 ----------
    private val gestureDetector = GestureDetector(context, object : GestureDetector.SimpleOnGestureListener() {
        // 单击用 Confirmed：系统确认这不是双击的第一下后才触发，
        // 否则双击的第一下会先跑摸头/戳身体，把第二下挤掉（正在说话时尤其明显）
        override fun onSingleTapConfirmed(e: MotionEvent): Boolean {
            handleTap(e.x, e.y)
            return true
        }
        // 双击只做一件事：打开快捷提问框，别的什么都不碰
        override fun onDoubleTap(e: MotionEvent): Boolean {
            host.openQuickAsk()
            return true
        }
        override fun onDoubleTapEvent(e: MotionEvent): Boolean {
            return true   // 双击全程都算双击，不让后续事件再派生单击
        }
        override fun onLongPress(e: MotionEvent) {
            host.openMenu()
        }
        override fun onScroll(e1: MotionEvent?, e2: MotionEvent, dx: Float, dy: Float): Boolean {
            host.windowMoveBy(-dx.toInt(), -dy.toInt())
            return true
        }
    })

    override fun onTouchEvent(event: MotionEvent): Boolean {
        gestureDetector.onTouchEvent(event)
        if (event.action == MotionEvent.ACTION_UP) persistPosition()
        return true
    }

    private fun handleTap(x: Float, y: Float) {
        lastInteract = System.currentTimeMillis()
        // 宠物在视图内的区域（气泡外扩会把本体往下/右推）
        val petTop = padTop + extraT
        val petBottom = height - padBottom - extraB
        val py = (y - petTop) / petH
        if (state == "sleep") {
            setState("idle")
            affinity.bumpMood(-8)   // 睡得正香被吵醒，心情变差
            say(Lines.pick("wake") ?: "", 3500)
            return
        }
        if (py < 0.40) {
            // 摸头
            patCount++
            lastPatTime = System.currentTimeMillis()
            affinity.add(1)
            affinity.bumpMood(6)
            if (state == "shy") {
                setState("angry", 3.0f)
                say(Lines.pick("angry") ?: "", 3500)
            } else if (patCount >= 3) {
                patCount = 0
                setState("shy", 2.6f)
                say(Lines.pick("shy") ?: "", 4000)
            } else {
                setState("happy", 2.0f)
                say(Lines.pick("pat") ?: "", 3500)
            }
        } else {
            // 戳身体：短时间连戳会把她惹生气，好感倒扣
            val now = System.currentTimeMillis()
            if (now - lastBodyTapTime > 10_000) bodyTapCount = 0
            bodyTapCount++
            lastBodyTapTime = now
            if (bodyTapCount >= 5) {
                bodyTapCount = 0
                affinity.subtract(2)
                affinity.bumpMood(-6)
                setState("angry", 3.0f)
                say(Lines.pick("annoyed") ?: "", 3800)
            } else {
                affinity.add(1)
                affinity.bumpMood(3)
                say(Lines.pick("click") ?: "", 3500)
            }
        }
    }

    private fun persistPosition() {
        val (x, y) = host.windowPos()
        prefs.posX = x; prefs.posY = y
    }

    // ---------- 菜单操作 ----------
    fun changeOutfit(key: String) {
        if (key == outfit) return
        outfit = key
        prefs.outfit = key
        clearCaches()
        setState("idle")   // 内部会按新穿搭重测窗口
        affinity.add(2)
        affinity.bumpMood(6)
        val lines = Lines.pick("outfit_$key")?.let { listOf(it) }
            ?: listOfNotNull(Lines.pick("outfit_change"))
        say(lines.firstOrNull() ?: "", 4000)
    }

    fun changeSize(label: String) {
        prefs.sizeLabel = label
        prefs.sizePct = when (label) { "小" -> 22; "大" -> 40; else -> 30 }
        sizeChanged()
        requestLayout()
        host.windowMoveBy(0, 0)
    }

    fun startPomodoro(minutes: Int) {
        tools.pomodoro.start(minutes)
        setState("happy", 2.0f)
        say(Lines.format("pomodoro_start", "min" to minutes) ?: "", 4000)
    }
    fun stopPomodoro() {
        val wasActive = tools.pomodoro.active
        tools.pomodoro.stop()
        if (wasActive) {
            affinity.subtract(3)      // 半途撂挑子，她会记着
            affinity.bumpMood(-8)
        }
        say(Lines.pick("pomodoro_stop") ?: "", 3000)
    }

    fun toggleVoice(on: Boolean) {
        prefs.voiceEnabled = on
        if (!on) { tts.stop(); say("好吧……我先安静一会儿。", 3000) }
        else say("嗯，我会开口说话啦。", 3000)
    }
}
