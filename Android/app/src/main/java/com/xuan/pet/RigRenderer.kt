package com.xuan.pet

import android.content.res.AssetManager
import android.graphics.*
import org.json.JSONObject
import kotlin.math.sin

/** 伪 Live2D 骨架渲染 —— 从 rig.py 直译到 Android Canvas
 *
 * 分层素材：assets/rig/<outfit>/{body,head,head_blink}.png
 * body 完整底图，head 头顶到脖子软渐变层，可独立旋转/位移。
 */
class RigRenderer(private val assets: AssetManager, private val targetHeight: Int) {

    companion object {
        const val BASE_H = 600
        const val CUT_RATIO = 0.40f
        private const val DEF_MOUTH_X = 0.512f
        private const val DEF_MOUTH_Y = 0.356f
    }

    data class Params(
        val breath: Float = 0f,
        val tilt: Float = 0f,
        val dx: Float = 0f,
        val dy: Float = 0f,
        val mouth: Float = 0f,
        val blink: Boolean = false,
    )

    private val mouthMap = loadMouth()
    private val cache = HashMap<String, Bitmap>()

    private fun loadMouth(): Map<String, Pair<Float, Float>> {
        val map = HashMap<String, Pair<Float, Float>>()
        try {
            val text = assets.open("rig/mouth.json").bufferedReader().use { it.readText() }
            val root = JSONObject(text)
            for (key in root.keys()) {
                val o = root.getJSONObject(key)
                map[key] = o.getDouble("x").toFloat() to o.getDouble("y").toFloat()
            }
        } catch (_: Exception) { }
        return map
    }

    fun mouthOf(outfit: String): Pair<Float, Float> =
        mouthMap[outfit] ?: (DEF_MOUTH_X to DEF_MOUTH_Y)

    fun available(outfit: String): Boolean =
        runCatching { assets.open("rig/$outfit/head.png").close(); true }.getOrDefault(false)

    fun measure(outfit: String): Pair<Int, Int> {
        val body = scaled(outfit, "body", 1)
        return body.width to body.height
    }

    private fun loadRaw(path: String): Bitmap? =
        runCatching { BitmapFactory.decodeStream(assets.open(path)) }.getOrNull()

    private fun scaled(outfit: String, name: String, facing: Int): Bitmap {
        val key = "$outfit|$name|$facing|$targetHeight"
        cache[key]?.let { return it }
        val raw = loadRaw("rig/$outfit/$name.png")
            ?: loadRaw("rig/$outfit/head.png")!!
        val h = targetHeight
        val w = (raw.width.toFloat() * h / raw.height).toInt().coerceAtLeast(1)
        var bmp = Bitmap.createScaledBitmap(raw, w, h, true)
        if (facing < 0) {
            val m = Matrix().apply { preScale(-1f, 1f) }
            bmp = Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, m, true)
        }
        cache[key] = bmp
        return bmp
    }

    fun clearCache() = cache.clear()

    fun draw(canvas: Canvas, outfit: String, facing: Int, originX: Int, originY: Int, p: Params) {
        val body = scaled(outfit, "body", facing)
        val w = body.width
        val h = body.height
        val cx = originX + w / 2f
        val bottom = (originY + h).toFloat()

        val sx = 1f + 0.010f * p.breath
        val sy = 1f + 0.020f * p.breath
        val hdx = p.dx * h / BASE_H
        val hdy = p.dy * h / BASE_H

        val paint = Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG)

        // 1) 身体：以底边中心为锚点呼吸缩放
        canvas.save()
        canvas.translate(cx, bottom)
        canvas.scale(sx, sy)
        canvas.translate(-cx, -bottom)
        canvas.drawBitmap(body, originX.toFloat(), originY.toFloat(), paint)
        canvas.restore()

        // 2) 头部：绕脖子枢轴旋转 + 微位移 + 剪切，同时跟随呼吸缩放
        val headName = if (p.blink) "head_blink" else "head"
        val head = scaled(outfit, headName, facing)
        val pivotX = originX + w / 2f
        val pivotY = originY + h * CUT_RATIO

        canvas.save()
        canvas.translate(pivotX + hdx, pivotY + hdy)   // 外层
        canvas.rotate(p.tilt)
        canvas.skew(0.022f * sin(Math.toRadians(p.tilt.toDouble())).toFloat(), 0f)
        canvas.translate(-pivotX, -pivotY)              // 绕枢轴旋转后必须移回，否则整层偏移
        canvas.translate(cx, bottom)                    // 内层呼吸缩放
        canvas.scale(sx, sy)
        canvas.translate(-cx, -bottom)
        canvas.drawBitmap(head, originX.toFloat(), originY.toFloat(), paint)

        // 3) 口型（跟随头部变换）
        if (p.mouth > 0.02f) drawMouth(canvas, outfit, facing, w, h, originX, originY, p.mouth)
        canvas.restore()
    }

    private fun drawMouth(canvas: Canvas, outfit: String, facing: Int, w: Int, h: Int,
                          ox: Int, oy: Int, mouth: Float) {
        val (rx, ry) = mouthOf(outfit)
        val mxRatio = if (facing > 0) rx else (1f - rx)
        val mx = ox + w * mxRatio
        val my = oy + h * ry
        val mw = w * 0.032f
        val mh = h * (0.004f + 0.030f * mouth.coerceAtMost(1f))
        val top = my - mh * 0.18f
        val rect = RectF(mx - mw / 2, top, mx + mw / 2, top + mh)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
        paint.color = Color.argb(235, 150, 84, 88)
        canvas.drawOval(rect, paint)
        paint.color = Color.argb(225, 92, 44, 50)
        val inner = RectF(mx - mw * 0.30f, top + mh * 0.22f, mx + mw * 0.30f, top + mh * 0.72f)
        canvas.drawOval(inner, paint)
    }
}
