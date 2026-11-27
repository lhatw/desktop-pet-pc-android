package com.xuan.pet

import android.app.*
import android.content.Context
import android.content.Intent
import android.graphics.PixelFormat
import android.graphics.Rect
import android.os.Build
import android.os.IBinder
import android.util.DisplayMetrics
import android.view.*
import android.widget.RemoteViews
import androidx.core.app.NotificationCompat

/** 悬浮窗 + 前台服务 */
class PetService : Service() {

    companion object {
        const val CHANNEL_ID = "xuan_pet_service"
        const val NOTIF_ID = 1001
        const val EXTRA_ACTION = "action"
        const val EXTRA_VALUE = "value"
        // action 常量
        const val A_SHOW = "show"
        const val A_HIDE = "hide"
        const val A_QUIT = "quit"
        const val A_OUTFIT = "outfit"
        const val A_SIZE = "size"
        const val A_SIZE_PCT = "size_pct"
        const val A_VOICE = "voice"
        const val A_CHIME = "chime"
        const val A_ALPHA = "alpha"
        const val A_POMO = "pomo_start"
        const val A_POMO_STOP = "pomo_stop"
        const val A_TODO_VIEW = "todo_view"
        const val A_TODO_ADD = "todo_add"
        const val A_TODO_TOGGLE = "todo_toggle"

        @Volatile var instance: PetService? = null
    }

    private var wm: WindowManager? = null
    private var lp: WindowManager.LayoutParams? = null
    var view: PetOverlayView? = null
        private set

    override fun onCreate() {
        super.onCreate()
        instance = this
        wm = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        createNotificationChannel()
        startForeground(NOTIF_ID, buildNotification())
        showOverlay()
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(CHANNEL_ID, getString(R.string.notif_channel),
                NotificationManager.IMPORTANCE_LOW).apply { setShowBadge(false) }
            (getSystemService(NotificationManager::class.java)).createNotificationChannel(ch)
        }
    }

    private fun buildNotification(): Notification {
        val menuIntent = Intent(this, MenuActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_MULTIPLE_TASK)
        val pi = PendingIntent.getActivity(
            this, 0, menuIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(getString(R.string.notif_title))
            .setContentText(getString(R.string.notif_text))
            .setOngoing(true)
            .setContentIntent(pi)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
    }

    private fun showOverlay() {
        val v = PetOverlayView(this)
        v.host = object : PetOverlayView.Host {
            override fun windowMoveBy(dx: Int, dy: Int) = moveWindow(dx, dy)
            override fun windowPos(): Pair<Int, Int> = lp!!.x to lp!!.y
            override fun screenBounds(): Rect {
                val dm = DisplayMetrics().also { wm?.defaultDisplay?.getRealMetrics(it) }
                return Rect(0, 0, dm.widthPixels, dm.heightPixels)
            }
            override fun openMenu() = this@PetService.openMenu()
            override fun openQuickAsk() {
                // NEW_TASK + MULTIPLE_TASK：服务上下文启动时若只用 NEW_TASK，
                // 系统只会把旧任务按上次栈顶状态（如设置页）调到前台，QuickAsk 根本不会创建
                startActivity(Intent(this@PetService, QuickAskActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_MULTIPLE_TASK))
            }
            override fun hidePet() { removeView(); stopSelf() }
            override fun quit() { removeView(); stopSelf() }
        }
        view = v
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        else @Suppress("DEPRECATION") WindowManager.LayoutParams.TYPE_PHONE

        val prefs = Prefs(this)
        val dm = DisplayMetrics().also { wm?.defaultDisplay?.getRealMetrics(it) }
        val (winW, winH) = v.windowSize()
        // 默认落右下角：必须按实际窗口宽高计算，否则会定位到视界外
        val defX = (dm.widthPixels - winW - 24).coerceAtLeast(0)
        val defY = (dm.heightPixels - winH - 160).coerceAtLeast(0)
        val maxX = (dm.widthPixels - winW).coerceAtLeast(0)
        val maxY = (dm.heightPixels - winH).coerceAtLeast(0)
        val startX = if (prefs.posX != Int.MIN_VALUE) prefs.posX.coerceIn(-v.leftPad(), maxX) else defX
        val startY = if (prefs.posY != Int.MIN_VALUE) prefs.posY.coerceIn(-v.topPad(), maxY) else defY

        lp = WindowManager.LayoutParams(
            winW, winH,   // 显式尺寸：WRAP_CONTENT 的异步测量会让气泡扩窗期间窗口停在旧大小导致截断
            startX, startY, type,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT
        ).apply { gravity = Gravity.TOP or Gravity.LEFT }

        wm?.addView(v, lp)
        v.start()
    }

    // 屏幕尺寸缓存：getRealMetrics 是跨进程调用，拖动时每帧调用一次会导致明显卡顿
    private var screenW = 0
    private var screenH = 0

    fun moveWindow(dx: Int, dy: Int) {
        val p = lp ?: return
        val v = view ?: return
        if (screenW == 0) {
            val dm = DisplayMetrics().also { wm?.defaultDisplay?.getRealMetrics(it) }
            screenW = dm.widthPixels; screenH = dm.heightPixels
        }
        val (winW, winH) = v.windowSize()
        // 钳制在屏内：顶部/左侧允许负偏移（外扩区是气泡，宠物本体应能贴到屏幕边）
        p.x = (p.x + dx).coerceIn(-v.leftPad(), (screenW - winW).coerceAtLeast(-v.leftPad()))
        p.y = (p.y + dy).coerceIn(-v.topPad(), (screenH - winH).coerceAtLeast(-v.topPad()))
        // 窗口尺寸必须显式同步：WRAP_CONTENT 的尺寸更新要等下一次测量布局，
        // 气泡扩窗/收窗后窗口仍停在旧尺寸，本体和气泡超出旧边界的部分会被裁掉
        if (p.width != winW || p.height != winH) { p.width = winW; p.height = winH }
        try { wm?.updateViewLayout(v, p) } catch (_: Exception) {}
    }

    fun openMenu() {
        startActivity(Intent(this, MenuActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_MULTIPLE_TASK))
    }

    private fun removeView() {
        view?.stop()
        try { wm?.removeView(view) } catch (_: Exception) {}
        view = null
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val action = intent?.getStringExtra(EXTRA_ACTION)
        when (action) {
            A_HIDE -> { removeView(); stopSelf() }
            A_QUIT -> { removeView(); stopSelf() }
            A_OUTFIT -> intent.getStringExtra(EXTRA_VALUE)?.let { view?.changeOutfit(it) }
            A_SIZE -> intent.getStringExtra(EXTRA_VALUE)?.let { view?.changeSize(it) }
            A_SIZE_PCT -> view?.setSizePercent(intent.getIntExtra(EXTRA_VALUE, 30))
            A_VOICE -> view?.toggleVoice(intent.getBooleanExtra(EXTRA_VALUE, true))
            A_CHIME -> { view?.let { it.prefs.chimeEnabled = intent.getBooleanExtra(EXTRA_VALUE, true) } }
            A_ALPHA -> view?.setAlphaPercent(intent.getIntExtra(EXTRA_VALUE, 100))
            A_POMO -> view?.startPomodoro(intent.getIntExtra(EXTRA_VALUE, 25))
            A_POMO_STOP -> view?.stopPomodoro()
            A_TODO_ADD -> intent.getStringExtra(EXTRA_VALUE)?.let {
                if (view!!.tools.addTodo(it)) view?.say(Lines.pick("todo_ok") ?: "", 3000)
                else view?.say(Lines.pick("todo_empty_input") ?: "", 3000)
            }
            A_TODO_TOGGLE -> view?.tools?.toggleTodo(intent.getIntExtra(EXTRA_VALUE, 0))
            A_TODO_VIEW -> view?.say(view!!.tools.todosFull(), 6000)
            A_SHOW, null -> { if (view == null) showOverlay() }
        }
        return START_STICKY
    }

    override fun onDestroy() {
        removeView()
        instance = null
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
