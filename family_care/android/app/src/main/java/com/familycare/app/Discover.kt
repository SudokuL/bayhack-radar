package com.familycare.app

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import okhttp3.Request
import java.net.Inet4Address
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/**
 * 同一 WiFi 里自动找家人看护服务：现场树莓派走 DHCP，IP 可能变。
 * 扫手机所在 /24 网段的 8100 端口，用所选演示账号请求 /v1/home，能读出家庭数据才算找到。
 */
object Discover {
    const val PORT = 8100
    private val quick = ApiClient.http.newBuilder()
        .connectTimeout(700, TimeUnit.MILLISECONDS).readTimeout(2, TimeUnit.SECONDS)
        .callTimeout(3, TimeUnit.SECONDS).build()

    /** 手机当前 WiFi / 以太网的 IPv4 地址，如 192.168.100.105；没有返回 null。 */
    fun localIpv4(ctx: Context): String? {
        val cm = ctx.getSystemService(ConnectivityManager::class.java) ?: return null
        val nets = cm.allNetworks.filter {
            val c = cm.getNetworkCapabilities(it) ?: return@filter false
            c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || c.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
        }
        // 先 WiFi / 以太网，没有再退到当前网络的内网地址（有的机型 / 模拟器把局域网报成蜂窝）
        for (n in nets + listOfNotNull(cm.activeNetwork)) {
            val lp = cm.getLinkProperties(n) ?: continue
            lp.linkAddresses.map { it.address }
                .firstOrNull { it is Inet4Address && !it.isLoopbackAddress && (n in nets || it.isSiteLocalAddress) }
                ?.let { return it.hostAddress }
        }
        return null
    }

    private val direct = quick.newBuilder().connectTimeout(2500, TimeUnit.MILLISECONDS).callTimeout(5, TimeUnit.SECONDS).build()

    /** 登录前先快速试一下填的地址（Tailscale 中继可能慢一点，给 2.5 秒）。 */
    suspend fun probe(base: String, token: String): Boolean = withContext(Dispatchers.IO) { ok(base, token, direct) }

    private fun ok(base: String, token: String, c: okhttp3.OkHttpClient = quick): Boolean = runCatching {
        val req = Request.Builder().url("$base/v1/home").header("Authorization", "Bearer $token").build()
        c.newCall(req).execute().use { r ->
            r.isSuccessful && r.body?.string().orEmpty().let { it.contains("\"household") || it.contains("\"devices") }
        }
    }.getOrDefault(false)

    /** 先试 prefer（上次 / 默认地址的主机），再扫整段；返回 http://ip:8100 或 null。 */
    suspend fun find(ctx: Context, token: String, prefer: String?): String? = withContext(Dispatchers.IO) {
        val me = localIpv4(ctx) ?: return@withContext null
        val prefix = me.substringBeforeLast('.')
        val hosts = (1..254).map { "$prefix.$it" }.filter { it != me }
        val first = prefer?.takeIf { it.startsWith("$prefix.") }
        val order = listOfNotNull(first) + hosts.filter { it != first }
        val found = AtomicReference<String?>(null)
        val gate = Semaphore(48)
        coroutineScope {
            order.map { h ->
                async {
                    gate.withPermit {
                        if (found.get() == null) {
                            val b = "http://$h:$PORT"
                            if (ok(b, token)) found.compareAndSet(null, b)
                        }
                    }
                }
            }.awaitAll()
        }
        found.get()
    }
}
