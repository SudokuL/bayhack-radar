package com.familycare.app

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import android.os.IBinder
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * 接收提醒的前台服务。黑客松版本没有接 FCM：保持一条到家庭服务的 SSE 长连接（GET /v1/me/stream），
 * 收到 FALL_ALERT / TEST 就弹系统通知（即 P04 锁屏提醒），断线指数退避重连。
 */
class AlertService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var loop: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val n = NotificationCompat.Builder(this, Notifier.CH_SERVICE)
            .setSmallIcon(R.drawable.ic_bell).setContentTitle("家人看护正在守候")
            .setContentText("保持连接以便第一时间收到倒地提醒")
            .setContentIntent(Notifier.openApp(this, null)).setOngoing(true).build()
        ServiceCompat.startForeground(this, Notifier.ID_SERVICE, n,
            if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING else 0)
        if (loop?.isActive != true) loop = scope.launch { run() }
        return START_STICKY
    }

    private suspend fun run() {
        var backoff = 2_000L
        while (scope.isActive) {
            val client = Settings.client() ?: break
            try {
                ApiClient.stream.newCall(client.streamRequest(Settings.installationId)).execute().use { r ->
                    if (r.code == 401 || r.code == 403) {
                        Log.w(TAG, "推送连接被拒 ${r.code}")
                        delay(30_000)
                        return@use
                    }
                    if (!r.isSuccessful) throw java.io.IOException("HTTP ${r.code}")
                    val src = r.body!!.source()
                    var event = "message"
                    val data = StringBuilder()
                    while (scope.isActive) {
                        val line = src.readUtf8Line() ?: break
                        when {
                            line.isEmpty() -> {
                                if (data.isNotEmpty()) handle(event, data.toString())
                                event = "message"; data.clear()
                            }
                            line.startsWith(":") -> Unit
                            line.startsWith("event:") -> event = line.substring(6).trim()
                            line.startsWith("data:") -> data.append(line.substring(5).trim())
                        }
                        if (event == "hello") { Bus.streamConnected.value = true; backoff = 2_000L }
                    }
                }
            } catch (e: Exception) {
                Log.i(TAG, "推送连接中断：${e.message}")
            }
            Bus.streamConnected.value = false
            delay(backoff)
            backoff = (backoff * 2).coerceAtMost(30_000L)
        }
        Bus.streamConnected.value = false
    }

    private fun handle(event: String, data: String) {
        val msg = runCatching { ApiClient.json.decodeFromString(PushMsg.serializer(), data) }.getOrNull() ?: return
        when (event) {
            "push" -> {
                Notifier.show(this, msg)
                Bus.sync.tryEmit(msg)
            }
            "sync" -> Bus.sync.tryEmit(msg)
        }
    }

    override fun onDestroy() {
        scope.cancel()
        Bus.streamConnected.value = false
        super.onDestroy()
    }

    companion object {
        private const val TAG = "AlertService"
        fun start(ctx: Context) {
            if (Settings.token == null) return
            ContextCompat.startForegroundService(ctx, Intent(ctx, AlertService::class.java))
        }
        fun stop(ctx: Context) = ctx.stopService(Intent(ctx, AlertService::class.java))
    }
}

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) AlertService.start(ctx)
    }
}

object Notifier {
    const val CH_SERVICE = "service"
    const val CH_TEST = "test"
    const val ID_SERVICE = 1
    const val EXTRA_EVENT = "eventId"

    /** Android 8 以后渠道的声音 / 振动创建后改不了，所以按本人偏好的四种组合各建一个渠道。 */
    private fun alertChannel(sound: Boolean, vib: Boolean) = "alert_" + (if (sound) "s" else "") + (if (vib) "v" else "") + "_q"

    fun createChannels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CH_SERVICE, "后台连接", NotificationManager.IMPORTANCE_MIN).apply {
            description = "保持接收提醒的常驻通知"; setShowBadge(false)
        })
        nm.createNotificationChannel(NotificationChannel(CH_TEST, "测试提醒", NotificationManager.IMPORTANCE_HIGH).apply {
            description = "你自己发出的通知测试"
        })
        val attrs = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM)
            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()
        for (s in listOf(true, false)) for (v in listOf(true, false)) {
            val label = "倒地提醒" + when {
                s && v -> "（铃声＋振动）"; s -> "（仅铃声）"; v -> "（仅振动）"; else -> "（静音）"
            }
            nm.createNotificationChannel(NotificationChannel(alertChannel(s, v), label, NotificationManager.IMPORTANCE_HIGH).apply {
                description = "家里检测到疑似倒地时提醒你"
                lockscreenVisibility = android.app.Notification.VISIBILITY_PRIVATE
                if (s) setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM), attrs) else setSound(null, null)
                enableVibration(v)
                if (v) vibrationPattern = longArrayOf(0, 600, 300, 600, 300, 600)
            })
        }
    }

    fun openApp(ctx: Context, eventId: String?): PendingIntent {
        val i = Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        if (eventId != null) i.putExtra(EXTRA_EVENT, eventId)
        return PendingIntent.getActivity(ctx, eventId?.hashCode() ?: 0, i,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    }

    fun enabled(ctx: Context): Boolean {
        if (!NotificationManagerCompat.from(ctx).areNotificationsEnabled()) return false
        return Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
    }

    fun show(ctx: Context, m: PushMsg) {
        if (!enabled(ctx)) return
        val nm = NotificationManagerCompat.from(ctx)
        if (m.type == "TEST") {   // 测试消息：没有真实 eventId，点开只进 App 首页
            val n = NotificationCompat.Builder(ctx, CH_TEST).setSmallIcon(R.drawable.ic_bell)
                .setContentTitle(m.title ?: "测试提醒").setContentText(m.body ?: "这是你发出的通知测试，无需处理。")
                .setAutoCancel(true).setContentIntent(openApp(ctx, null)).build()
            try { nm.notify(2, n) } catch (_: SecurityException) {}
            return
        }
        val eid = m.eventId ?: return
        val pub = NotificationCompat.Builder(ctx, alertChannel(Settings.sound, Settings.vibration))
            .setSmallIcon(R.drawable.ic_bell).setContentTitle("家人看护").setContentText("家人看护有新提醒，请解锁查看").build()
        val n = NotificationCompat.Builder(ctx, alertChannel(Settings.sound, Settings.vibration))
            .setSmallIcon(R.drawable.ic_bell).setColor(0xFFFA7A2E.toInt())
            .setContentTitle(m.title ?: "家里疑似有人倒地").setContentText(m.body ?: "请立即确认情况")
            .setStyle(NotificationCompat.BigTextStyle().bigText(m.body))
            .setPriority(NotificationCompat.PRIORITY_MAX).setCategory(NotificationCompat.CATEGORY_ALARM)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE).setPublicVersion(pub)
            .setAutoCancel(true).setContentIntent(openApp(ctx, eid))
            .addAction(0, "查看提醒", openApp(ctx, eid)).build()
        // 同一 eventId 用同一个通知编号：重复推送合并成一条
        try { nm.notify("event", eid.hashCode(), n) } catch (_: SecurityException) {}
    }

    fun cancelEvent(ctx: Context, eid: String) = NotificationManagerCompat.from(ctx).cancel("event", eid.hashCode())
}
