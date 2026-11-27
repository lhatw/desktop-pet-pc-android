package com.xuan.pet

import android.content.Context
import android.media.MediaPlayer
import android.speech.tts.TextToSpeech
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import java.util.concurrent.ConcurrentLinkedQueue
import kotlin.math.sqrt

/** Breeze TTS 优先，失败/禁用时降级到安卓系统 TTS
 *
 * 口型同步：下载 WAV 后本地解析算出 20fps 能量包络，播放时按 position 取帧。
 */
class TtsEngine(private val context: Context) {

    data class Cfg(
        val enabled: Boolean = true,
        val baseUrl: String = "https://api.breeze.blue/v1",
        val apiKey: String = "",
        val voiceId: String = "voc_jqx644749rna",
        val model: String = "breeze-tts-2",
        val language: String = "zh",
        val speed: Double = 0.95,
        val volume: Double = 1.0,
        val instructions: String = "温柔、亲近、带一点撒娇的语气，语速稍慢，句尾自然收住。",
    )

    var cfg = loadCfg()
    private val cacheDir = File(context.cacheDir, "tts").apply { mkdirs() }
    private var player: MediaPlayer? = null
    private var envelope: FloatArray = FloatArray(0)
    private var envDuration = 0.0
    @Volatile var speaking = false
        private set
    @Volatile private var stopFlag = false

    private var sysTts: TextToSpeech? = null
    private var sysReady = false
    private var sysEnvelope = FloatArray(0)
    private var sysStart = 0L

    fun currentLevel(): Float {
        if (!speaking) return 0f
        if (envelope.isNotEmpty() && player != null) {
            // MediaPlayer 状态切换瞬间取 position 可能抛 IllegalStateException，防护兜底
            val pos = runCatching { (player?.currentPosition ?: 0) / 1000.0 }.getOrDefault(0.0)
            val idx = (pos * ENV_FPS).toInt()
            if (idx in envelope.indices) return envelope[idx]
        }
        // 系统 TTS 兜底：用合成的近似包络
        if (sysEnvelope.isNotEmpty()) {
            val pos = (System.currentTimeMillis() - sysStart) / 1000.0
            val idx = (pos * ENV_FPS).toInt()
            if (idx in sysEnvelope.indices) return sysEnvelope[idx]
        }
        return 0f
    }

    fun isBreezeEnabled() = cfg.enabled && cfg.apiKey.isNotBlank() && cfg.voiceId.isNotBlank()

    fun stop() {
        stopFlag = true
        runCatching { player?.stop() }
        speaking = false
        envelope = FloatArray(0)
    }

    fun speak(text: String, onDone: (() -> Unit)? = null) {
        if (text.isBlank()) return
        stop()
        stopFlag = false
        if (isBreezeEnabled()) {
            Thread({ speakBreeze(text, onDone) }, "tts-breeze").start()
        } else {
            speakSystem(text, onDone)
        }
    }

    // ---------- Breeze ----------

    private fun cacheFile(text: String): File {
        val k = text.hashCode().toUInt().toString(16)
        return File(cacheDir, "$k.wav")
    }

    private fun speakBreeze(text: String, onDone: (() -> Unit)?) {
        try {
            val file = synthesize(text)
            if (stopFlag) return
            val (env, dur) = buildEnvelope(file)
            envelope = env
            envDuration = dur
            val mp = MediaPlayer().apply {
                setDataSource(file.absolutePath)
                prepare()
                setVolume(cfg.volume.toFloat(), cfg.volume.toFloat())
                setOnCompletionListener {
                    speaking = false
                    envelope = FloatArray(0)
                    onDone?.invoke()
                }
            }
            player = mp
            speaking = true
            mp.start()
        } catch (e: Exception) {
            // 失败降级到系统 TTS
            if (!stopFlag) speakSystem(text, onDone)
        }
    }

    private fun synthesize(text: String): File {
        val file = cacheFile(text)
        if (file.exists() && file.length() > 2000) return file

        val url = URL("${cfg.baseUrl}/text-to-speech/${cfg.voiceId}?output_format=wav_24000")
        val body = JSONObject().apply {
            put("text", text)
            put("model_id", cfg.model)
            put("language_code", cfg.language)
            if (cfg.instructions.isNotBlank()) put("instructions", cfg.instructions)
            val vs = JSONObject().apply {
                put("speed", cfg.speed)
                put("volume", cfg.volume)
            }
            put("voice_settings", vs)
        }.toString().toByteArray(Charsets.UTF_8)

        val conn = (url.openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            doOutput = true
            setRequestProperty("Authorization", "Bearer ${cfg.apiKey}")
            setRequestProperty("Content-Type", "application/json")
            connectTimeout = 15000
            readTimeout = 120000
        }
        conn.outputStream.use { it.write(body) }
        if (conn.responseCode != 200) error("HTTP ${conn.responseCode}")
        val bytes = conn.inputStream.use { it.readBytes() }
        val tmp = File(file.absolutePath + ".part")
        tmp.writeBytes(bytes)
        tmp.renameTo(file)
        return file
    }

    private fun buildEnvelope(file: File): Pair<FloatArray, Double> {
        // 解析 WAV PCM16
        val bytes = file.readBytes()
        if (bytes.size < 44) return FloatArray(0) to 0.0
        val bb = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        val rate = bb.getInt(24)
        val channels = bb.getShort(22).toInt()
        val bits = bb.getShort(34).toInt()
        val dataOff = findDataChunk(bytes)
        if (rate <= 0 || bits != 16 || dataOff < 0) return FloatArray(0) to 0.0
        val pcm = ByteBuffer.wrap(bytes, dataOff, bytes.size - dataOff)
            .order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        val n = pcm.remaining()
        if (n == 0) return FloatArray(0) to 0.0
        val arr = FloatArray(n)
        for (i in 0 until n) arr[i] = pcm[i] / 32768f
        // 多声道取平均
        val mono = if (channels > 1) {
            val m = FloatArray(n / channels)
            for (i in m.indices) {
                var s = 0f
                for (c in 0 until channels) s += arr[i * channels + c]
                m[i] = s / channels
            }
            m
        } else arr
        val dur = mono.size.toDouble() / rate
        val step = (rate / ENV_FPS).toInt().coerceAtLeast(1)
        val env = ArrayList<Float>()
        var i = 0
        while (i < mono.size) {
            val end = (i + step).coerceAtMost(mono.size)
            var sum = 0.0
            for (j in i until end) sum += mono[j] * mono[j]
            env.add(sqrt(sum / (end - i)).toFloat())
            i = end
        }
        val peak = env.maxOrNull() ?: 0f
        if (peak <= 1e-6f) return FloatArray(0) to dur
        val out = FloatArray(env.size)
        for (i in env.indices) out[i] = (env[i] / peak).pow(0.65f).coerceAtMost(1f)
        return out to dur
    }

    private fun findDataChunk(bytes: ByteArray): Int {
        var i = 12
        while (i + 8 <= bytes.size) {
            val id = String(bytes, i, 4)
            val size = ByteBuffer.wrap(bytes, i + 4, 4).order(ByteOrder.LITTLE_ENDIAN).int
            if (id == "data") return i + 8
            i += 8 + size + (size and 1)
        }
        return -1
    }

    // ---------- 系统 TTS 兜底 ----------

    private fun ensureSysTts() {
        if (sysTts != null) return
        sysTts = TextToSpeech(context.applicationContext) { status ->
            sysReady = status == TextToSpeech.SUCCESS
            sysTts?.language = Locale.CHINESE
        }
    }

    private fun speakSystem(text: String, onDone: (() -> Unit)?) {
        ensureSysTts()
        // 近似包络：按字数估时长，生成起伏
        val dur = (0.18 + text.length * 0.18).toDouble()
        val n = (dur * ENV_FPS).toInt().coerceAtLeast(4)
        sysEnvelope = FloatArray(n)
        for (i in 0 until n) {
            val t = i.toFloat() / n
            sysEnvelope[i] = (0.4f + 0.5f * kotlin.math.sin(t * 18f) * kotlin.math.sin(t * 3.14f)).coerceIn(0f, 1f)
        }
        sysStart = System.currentTimeMillis()
        speaking = true
        sysTts?.setOnUtteranceProgressListener(object : android.speech.tts.UtteranceProgressListener() {
            override fun onDone(utteranceId: String?) {
                speaking = false
                sysEnvelope = FloatArray(0)
                onDone?.invoke()
            }
            override fun onError(utteranceId: String?) {
                speaking = false
                sysEnvelope = FloatArray(0)
            }
            @Deprecated("Deprecated in Java") override fun onStart(utteranceId: String?) {}
        })
        val params = HashMap<String, String>().apply {
            put(TextToSpeech.Engine.KEY_PARAM_UTTERANCE_ID, "xuan")
            put(TextToSpeech.Engine.KEY_PARAM_VOLUME, cfg.volume.toString())
        }
        sysTts?.speak(text, TextToSpeech.QUEUE_FLUSH, params)
    }

    private fun loadCfg(): Cfg {
        // 优先读 app 私有配置（可被菜单修改持久化），否则默认
        val f = File(context.filesDir, "tts_config.json")
        if (f.exists()) runCatching {
            val o = JSONObject(f.readText())
            return Cfg(
                enabled = o.optBoolean("enabled", true),
                baseUrl = o.optString("base_url", "https://api.breeze.blue/v1"),
                apiKey = o.optString("api_key", ""),
                voiceId = o.optString("voice_id", "voc_jqx644749rna"),
                model = o.optString("model", "breeze-tts-2"),
                language = o.optString("language", "zh"),
                speed = o.optDouble("speed", 0.95),
                volume = o.optDouble("volume", 1.0),
                instructions = o.optString("instructions", "温柔、亲近、带一点撒娇的语气，语速稍慢，句尾自然收住。"),
            )
        }
        return Cfg()
    }

    fun saveCfg() {
        val f = File(context.filesDir, "tts_config.json")
        f.writeText(JSONObject().apply {
            put("enabled", cfg.enabled)
            put("base_url", cfg.baseUrl)
            put("api_key", cfg.apiKey)
            put("voice_id", cfg.voiceId)
            put("model", cfg.model)
            put("language", cfg.language)
            put("speed", cfg.speed)
            put("volume", cfg.volume)
            put("instructions", cfg.instructions)
        }.toString())
    }

    companion object {
        private const val ENV_FPS = 20.0
    }
}

private fun Float.pow(exp: Float): Float = Math.pow(this.toDouble(), exp.toDouble()).toFloat()
