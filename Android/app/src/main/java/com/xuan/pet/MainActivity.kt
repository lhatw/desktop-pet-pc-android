package com.xuan.pet

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.Gravity
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat

/** 启动入口：申请悬浮窗 + 通知权限，然后拉起服务 */
class MainActivity : AppCompatActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        buildUi()
    }

    override fun onResume() {
        super.onResume()
        if (canProceed()) launchPet()
    }

    private fun buildUi() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(60, 120, 60, 60)
            gravity = Gravity.CENTER_HORIZONTAL
        }
        val title = TextView(this).apply {
            text = "小雪桌宠"; textSize = 26f; gravity = Gravity.CENTER
        }
        val msg = TextView(this).apply {
            text = "需要授权「悬浮窗」和「通知」权限，她才能住在你的桌面上。\n\n授予后会自动启动。"; textSize = 15f
            setPadding(0, 40, 0, 40); gravity = Gravity.CENTER
        }
        val btn = Button(this).apply { text = "去授权并启动"; textSize = 18f }
        btn.setOnClickListener { requestAll() }
        val settings = Button(this).apply { text = "设置"; textSize = 16f }
        settings.setOnClickListener { startActivity(Intent(this, SettingsActivity::class.java)) }
        root.addView(title); root.addView(msg); root.addView(btn); root.addView(settings)
        setContentView(root)
    }

    private fun canProceed(): Boolean {
        val overlay = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) Settings.canDrawOverlays(this) else true
        val notif = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU)
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == android.content.pm.PackageManager.PERMISSION_GRANTED
        else true
        return overlay && notif
    }

    private fun requestAll() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(this)) {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:$packageName")))
        }
    }

    private fun launchPet() {
        val i = Intent(this, PetService::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) startForegroundService(i) else startService(i)
        finish()
    }
}
