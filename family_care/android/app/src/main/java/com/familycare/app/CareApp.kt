package com.familycare.app

import android.app.Application
import android.content.Context
import android.content.SharedPreferences
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import java.util.UUID

class CareApp : Application() {
    override fun onCreate() {
        super.onCreate()
        Settings.init(this)
        Notifier.createChannels(this)
    }
}

/** 演示登录用的身份：对应后端 seed.json 里的测试令牌（只在内网联调用，不是真实账号）。 */
data class DemoUser(val userId: String, val name: String, val token: String)

val DEMO_USERS = listOf(
    DemoUser("u1", "小林（管理员）", "demo-u1"),
    DemoUser("u2", "姐姐", "demo-u2"),
    DemoUser("u3", "哥哥", "demo-u3"),
)

object Settings {
    private lateinit var sp: SharedPreferences

    fun init(ctx: Context) {
        sp = ctx.getSharedPreferences("care", Context.MODE_PRIVATE)
        if (sp.getString("installationId", null) == null) {
            sp.edit().putString("installationId", "android-" + UUID.randomUUID().toString().take(8)).apply()
        }
    }

    val installationId: String get() = sp.getString("installationId", "")!!
    var server: String
        get() = sp.getString("server", BuildConfig.DEFAULT_SERVER)!!
        set(v) = sp.edit().putString("server", v).apply()
    var token: String?
        get() = sp.getString("token", null)
        set(v) = sp.edit().putString("token", v).apply()
    var userId: String?
        get() = sp.getString("userId", null)
        set(v) = sp.edit().putString("userId", v).apply()
    /** 本人手机提醒偏好的本地副本，推送到达时决定走哪个通知渠道（有声 / 振动）。 */
    var sound: Boolean
        get() = sp.getBoolean("sound", true)
        set(v) = sp.edit().putBoolean("sound", v).apply()
    var vibration: Boolean
        get() = sp.getBoolean("vibration", true)
        set(v) = sp.edit().putBoolean("vibration", v).apply()

    fun client(): ApiClient? = token?.let { ApiClient(server, it) }
}

/** 推送长连接 → 界面：刷新提示与连接状态。 */
object Bus {
    val sync = MutableSharedFlow<PushMsg>(extraBufferCapacity = 32)
    val streamConnected = MutableStateFlow(false)
}
