package com.familycare.app

import android.app.Application
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.UUID

/** 可选的提醒时长：演示用最短 3 秒，其余 5–90 秒每档 5 秒（与后端 LIMIT_CHOICES 一致）。 */
val LIMITS: List<Int> = listOf(3) + (5..90 step 5)

sealed interface Screen {
    data object Home : Screen
    data class RuleSetting(val deviceId: String) : Screen
    data class Room(val areaId: String) : Screen
    data class EventDetail(val eventId: String) : Screen
    data object Log : Screen
    data class DeviceDetail(val deviceId: String) : Screen
    data object Members : Screen
}

sealed interface Sheet {
    data object FamilyMenu : Sheet
    data class AreaInfo(val areaName: String?) : Sheet          // null = 添加看护区域
    data class RuleHelp(val deviceId: String) : Sheet
    data class PauseConfirm(val deviceId: String, val night: Boolean) : Sheet
    data class Period(val deviceId: String) : Sheet
    data class SyncFamily(val deviceId: String) : Sheet
    data object PhoneNotify : Sheet
    data class NotifyFamily(val eventId: String) : Sheet
    data class ConfirmSafe(val eventId: String) : Sheet
    data class NoPhone(val name: String) : Sheet
    data object Privacy : Sheet
    data class Connection(val deviceId: String) : Sheet
    data object LogHelp : Sheet
    data class Permission(val userId: String) : Sheet
    data object Invite : Sheet
}

class AppVm(app: Application) : AndroidViewModel(app) {
    var loggedIn by mutableStateOf(Settings.token != null)
    val stack = mutableStateListOf<Screen>(Screen.Home)

    var home by mutableStateOf<Home?>(null)
    var homeError by mutableStateOf<String?>(null)
    var homeLoadedAt by mutableStateOf(0L)

    val events = mutableStateMapOf<String, Event>()
    val eventErrors = mutableStateMapOf<String, String>()
    val rules = mutableStateMapOf<String, Rule>()       // 云端目标规则（设置页用）
    var ruleError by mutableStateOf<String?>(null)
    var ruleSaving by mutableStateOf(false)

    var logItems by mutableStateOf<List<Event>>(emptyList())
    var logCursor by mutableStateOf<String?>(null)
    var logLoaded by mutableStateOf(false)
    var logError by mutableStateOf<String?>(null)

    var sheet by mutableStateOf<Sheet?>(null)
    var toast by mutableStateOf<Pair<Long, String>?>(null)
    var busy by mutableStateOf(false)
    var discovering by mutableStateOf(false)
    var dialNumber by mutableStateOf<String?>(null)
    var nightTab by mutableStateOf(false)     // P02 当前查看的时段（只切换不提交）

    private val homeMutex = Mutex()
    private val ruleMutex = Mutex()
    private val pendingRid = mutableMapOf<String, String>()
    private var stepJob: Job? = null

    private val client get() = Settings.client()

    init {
        viewModelScope.launch {
            Bus.sync.collect { m ->
                refreshHome()
                m.eventId?.let { if (events.containsKey(it)) reloadEvent(it) }
                if (stack.lastOrNull() == Screen.Log) reloadLog()
                if (m.type == "HOME_UPDATED") stack.filterIsInstance<Screen.RuleSetting>().forEach { loadRule(it.deviceId, quiet = true) }
            }
        }
    }

    fun say(msg: String) { toast = System.nanoTime() to msg }

    // ---------------- 导航
    fun push(s: Screen) {
        if (stack.lastOrNull() != s) stack.add(s)
        when (s) {
            is Screen.EventDetail -> reloadEvent(s.eventId)
            is Screen.RuleSetting -> loadRule(s.deviceId)
            Screen.Log -> reloadLog()
            else -> refreshHome()
        }
    }

    fun back(): Boolean {
        if (sheet != null) { sheet = null; return true }
        if (stack.size > 1) { stack.removeAt(stack.lastIndex); refreshHome(); return true }
        return false
    }

    fun goHome() { stack.clear(); stack.add(Screen.Home); refreshHome() }

    /** 通知点进来：按 eventId 读最新状态，已结束的直接显示处理结果。 */
    fun openEvent(id: String) {
        sheet = null
        stack.removeAll { it is Screen.EventDetail && it.eventId == id }
        push(Screen.EventDetail(id))
    }

    // ---------------- 登录
    fun login(server: String, user: DemoUser, onError: (String) -> Unit) {
        val typed = server.trim().trimEnd('/')
        var url = if (typed.isEmpty()) "" else if (typed.startsWith("http")) typed else "http://$typed"
        busy = true
        viewModelScope.launch {
            try {
                // 填的地址连不上（或留空）时，在同一 WiFi 里自动找树莓派：现场 DHCP 可能换 IP
                val h = try {
                    if (url.isEmpty() || !Discover.probe(url, user.token)) throw ApiException(0, "NETWORK", "")
                    ApiClient(url, user.token).home()
                } catch (e: ApiException) {
                    if (e.status != 0) throw e
                    discovering = true
                    val host = url.removePrefix("http://").substringBefore(':').ifEmpty { null }
                    val found = Discover.find(getApplication(), user.token, host)
                        ?: throw ApiException(0, "NETWORK",
                            if (Discover.localIpv4(getApplication()) == null) "手机没连 WiFi，请先连上现场 WiFi 再进入"
                            else "在当前 WiFi 里没找到家庭服务，请确认和树莓派连的是同一个 WiFi")
                    url = found
                    say("已自动找到家庭服务 ${found.removePrefix("http://")}")
                    ApiClient(url, user.token).home()
                }
                Settings.server = url; Settings.token = user.token; Settings.userId = user.userId
                home = h; homeLoadedAt = System.currentTimeMillis(); homeError = null
                loggedIn = true
                stack.clear(); stack.add(Screen.Home)
                AlertService.start(getApplication())
                syncNotify(force = true)
            } catch (e: ApiException) {
                onError(if (e.status == 403) "这个账号没有家庭权限" else e.message)
            } finally { busy = false; discovering = false }
        }
    }

    fun logout() {
        val c = client
        viewModelScope.launch {
            runCatching {
                c?.updatePrefs(WritePreferences(Settings.installationId, Settings.sound, Settings.vibration,
                    home?.preferences?.permission ?: "UNKNOWN", "unbind"))
            }
            AlertService.stop(getApplication())
            Settings.token = null; Settings.userId = null
            home = null; events.clear(); rules.clear(); logItems = emptyList(); sheet = null
            loggedIn = false
        }
    }

    // ---------------- 读取
    fun refreshHome() {
        val c = client ?: return
        viewModelScope.launch {
            if (homeMutex.isLocked) return@launch
            homeMutex.withLock {
                try {
                    val h = c.home()
                    home = h; homeError = null; homeLoadedAt = System.currentTimeMillis()
                    Settings.sound = h.preferences.sound; Settings.vibration = h.preferences.vibration
                    h.latestEvent?.let { ev -> events[ev.eventId]?.let { if (ev.version >= it.version) events[ev.eventId] = ev } }
                    syncNotify(force = false)
                } catch (e: ApiException) {
                    handleAuth(e)
                    homeError = e.message
                }
            }
        }
    }

    fun reloadEvent(id: String) {
        val c = client ?: return
        viewModelScope.launch {
            try {
                val e = c.event(id)
                val old = events[id]
                if (old == null || e.version >= old.version) events[id] = e
                eventErrors.remove(id)
                if (e.status == "RESOLVED") Notifier.cancelEvent(getApplication(), id)
            } catch (e: ApiException) {
                handleAuth(e)
                eventErrors[id] = when (e.status) { 403, 404 -> "这条提醒已不存在或你没有权限查看"; else -> e.message }
                if (e.status == 403 || e.status == 404) events.remove(id)
            }
        }
    }

    fun loadRule(deviceId: String, quiet: Boolean = false) {
        val c = client ?: return
        viewModelScope.launch {
            try { rules[deviceId] = c.rule(deviceId); ruleError = null }
            catch (e: ApiException) { handleAuth(e); if (!quiet) ruleError = e.message }
        }
    }

    fun reloadLog() {
        val c = client ?: return
        viewModelScope.launch {
            try {
                val r = c.events(null)
                logItems = r.items; logCursor = r.nextCursor; logLoaded = true; logError = null
            } catch (e: ApiException) { handleAuth(e); logError = e.message }
        }
    }

    fun moreLog() {
        val c = client ?: return
        val cur = logCursor ?: return
        viewModelScope.launch {
            try {
                val r = c.events(cur)
                val seen = logItems.map { it.eventId }.toSet()
                logItems = logItems + r.items.filter { it.eventId !in seen }   // 以 eventId 去重，不让旧分页覆盖新状态
                logCursor = r.nextCursor
            } catch (e: ApiException) { say("加载更多失败：${e.message}") }
        }
    }

    private fun handleAuth(e: ApiException) {
        if (e.status == 401) { say("登录已失效，请重新登录"); logout() }
    }

    // ---------------- 事件处理（接手 / 通知家人 / 确认平安）
    fun act(e: Event, action: String, onDone: (Event) -> Unit = {}) {
        val c = client ?: return
        if (busy) return
        busy = true
        val key = "${e.eventId}:$action:${e.version}"
        val rid = pendingRid.getOrPut(key) { UUID.randomUUID().toString() }   // 超时重试沿用原 requestId
        viewModelScope.launch {
            try {
                val r = c.act(e.eventId, EventAction(rid, e.version, action, if (action == "resolve") true else null))
                pendingRid.remove(key)
                events[r.eventId] = r
                when (action) {
                    "claim" -> say("已接手，家人能看到你在处理")
                    "notify_family" -> say("已提交通知，送达情况取决于家人手机")
                }
                if (r.status == "RESOLVED") Notifier.cancelEvent(getApplication(), r.eventId)
                refreshHome()
                onDone(r)
            } catch (ex: ApiException) {
                handleAuth(ex)
                if (!ex.isNetwork) pendingRid.remove(key)
                say(if (ex.isTimeout) "网络超时，状态未确认，已刷新；需要时请再点一次" else ex.message)
                reloadEvent(e.eventId)
            } finally { busy = false }
        }
    }

    fun call(householdId: String, name: String) {
        val c = client ?: return
        viewModelScope.launch {
            try {
                val ct = c.contact(householdId)
                if (ct.phone.isNullOrBlank()) sheet = Sheet.NoPhone(ct.name) else dialNumber = ct.phone
            } catch (e: ApiException) { handleAuth(e); say(e.message) }
        }
    }

    // ---------------- 规则
    fun currentPeriodIsNight(r: Rule): Boolean {
        val now = java.time.ZonedDateTime.now(java.time.ZoneId.of(r.timezone)).toLocalTime().toString().take(5)
        return !(r.dayStart <= now && now < r.dayEnd)
    }

    /** 提交完整规则；expectedVersion 取当前读取的版本。失败还原旧值，冲突重新读取。 */
    fun saveRule(deviceId: String, okMsg: String = "已保存，待设备同步", change: (Rule) -> Rule) {
        val c = client ?: return
        val cur = rules[deviceId] ?: return
        val next = change(cur)
        rules[deviceId] = next
        viewModelScope.launch {
            ruleMutex.withLock {
                ruleSaving = true
                try {
                    val r = c.updateRule(deviceId, WriteRule(cur.version, next.timezone, next.dayStart, next.dayEnd,
                        next.day, next.night, next.syncFamily))
                    rules[deviceId] = r
                    say(okMsg)
                    refreshHome()
                } catch (e: ApiException) {
                    handleAuth(e)
                    rules[deviceId] = cur
                    if (e.code == "STALE_VERSION") { say("规则已被其他家人修改，已刷新，请确认后再改"); loadRule(deviceId) }
                    else say(e.message)
                } finally { ruleSaving = false }
            }
        }
    }

    /** 加减号：连按合并成一次提交。 */
    fun stepLimit(deviceId: String, night: Boolean, delta: Int) {
        val r = rules[deviceId] ?: return
        val w = if (night) r.night else r.day
        val i = LIMITS.indexOf(w.limitSec).let { if (it < 0) LIMITS.indexOfFirst { l -> l >= w.limitSec } else it }
        val v = LIMITS[(i + delta.coerceIn(-1, 1)).coerceIn(0, LIMITS.lastIndex)]
        if (v == w.limitSec) return
        rules[deviceId] = if (night) r.copy(night = w.copy(limitSec = v)) else r.copy(day = w.copy(limitSec = v))
        stepJob?.cancel()
        val base = stepBase ?: r
        stepBase = base
        stepJob = viewModelScope.launch {
            delay(600)
            val target = rules[deviceId] ?: return@launch
            rules[deviceId] = base
            stepBase = null
            saveRule(deviceId) { target.copy(version = it.version) }
        }
    }
    private var stepBase: Rule? = null

    fun setLimit(deviceId: String, night: Boolean, v: Int) = saveRule(deviceId) {
        if (night) it.copy(night = it.night.copy(limitSec = v)) else it.copy(day = it.day.copy(limitSec = v))
    }

    // ---------------- 本人手机偏好
    fun setPrefs(sound: Boolean, vibration: Boolean) {
        val c = client ?: return
        val h = home ?: return
        val old = h.preferences
        home = h.copy(preferences = old.copy(sound = sound, vibration = vibration))
        viewModelScope.launch {
            try {
                val p = c.updatePrefs(WritePreferences(Settings.installationId, sound, vibration, old.permission, "keep"))
                Settings.sound = p.sound; Settings.vibration = p.vibration
                home = home?.copy(preferences = p)
            } catch (e: ApiException) {
                handleAuth(e); home = home?.copy(preferences = old); say("保存失败：${e.message}")
            }
        }
    }

    /** 按系统通知权限绑定 / 解绑本机推送。force=false 时只在服务端记录和本机不一致时提交。 */
    fun syncNotify(force: Boolean) {
        val c = client ?: return
        val ctx = getApplication<Application>()
        val on = Notifier.enabled(ctx)
        val p = home?.preferences
        val perm = if (on) "GRANTED" else "DENIED"
        if (!force && p != null && p.permission == perm && p.tokenBound == on && (!on || p.installationId == Settings.installationId)) return
        viewModelScope.launch {
            try {
                val r = c.updatePrefs(WritePreferences(Settings.installationId, p?.sound ?: Settings.sound,
                    p?.vibration ?: Settings.vibration, perm, if (on) "bind" else "unbind",
                    if (on) "ANDROID" else null, if (on) "sse:${Settings.installationId}" else null))
                home = home?.copy(preferences = r)
            } catch (e: ApiException) { handleAuth(e) }
        }
    }

    fun sendTest() {
        val c = client ?: return
        viewModelScope.launch {
            try {
                c.testNotification(UUID.randomUUID().toString())
                say("测试提醒已排队，稍后会出现在本机通知里")
            } catch (e: ApiException) {
                handleAuth(e)
                say(if (e.code == "PUSH_NOT_READY") "本机通知未开启，请先在“倒地提醒 → 手机通知”里打开" else e.message)
            }
        }
    }
}
