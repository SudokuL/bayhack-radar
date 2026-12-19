package com.familycare.app

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.io.InterruptedIOException
import java.util.concurrent.TimeUnit

// ---------------- 数据结构：与交接包 openapi.json 一一对应

@Serializable data class Window(val enabled: Boolean, val limitSec: Int)

@Serializable
data class Rule(
    val deviceId: String, val version: Int, val timezone: String, val dayStart: String, val dayEnd: String,
    val day: Window, val night: Window, val syncFamily: Boolean,
)

@Serializable
data class WriteRule(
    val expectedVersion: Int, val timezone: String, val dayStart: String, val dayEnd: String,
    val day: Window, val night: Window, val syncFamily: Boolean,
)

@Serializable
data class Preferences(
    val installationId: String, val sound: Boolean, val vibration: Boolean, val permission: String,
    val tokenBound: Boolean,
)

@Serializable
data class WritePreferences(
    val installationId: String, val sound: Boolean, val vibration: Boolean, val permission: String,
    val tokenAction: String, val platform: String? = null, val pushToken: String? = null,
)

@Serializable data class Step(val kind: String, val at: String, val actorId: String? = null)

@Serializable
data class Event(
    val eventId: String, val householdId: String, val areaId: String, val areaName: String, val deviceId: String,
    val episodeId: String, val ruleVersion: Int, val detectedAt: String, val triggeredAt: String,
    val continuousStillSec: Int, val limitSec: Int, val receivedAt: String, val status: String, val version: Int,
    val handlerId: String? = null, val resolvedBy: String? = null, val resolvedAt: String? = null,
    val timeline: List<Step> = emptyList(),
)

@Serializable data class EventList(val items: List<Event>, val nextCursor: String? = null)

@Serializable
data class EventAction(
    val requestId: String, val expectedVersion: Int, val action: String, val confirmedSafe: Boolean? = null,
)

@Serializable data class Area(val areaId: String, val name: String, val deviceIds: List<String>)

@Serializable
data class Device(
    val deviceId: String, val name: String, val areaId: String, val online: Boolean, val lastSeenAt: String? = null,
    val monitoring: Boolean, val rule: Rule, val appliedRuleVersion: Int, val appliedRule: Rule? = null,
)

@Serializable data class Member(val userId: String, val name: String, val role: String, val priority: Int)
@Serializable data class ContactRef(val name: String, val householdId: String)
@Serializable data class Contact(val name: String, val phone: String? = null)
@Serializable data class DayStat(val date: String, val careSec: Int)
@Serializable data class Stats(val careDays: Int, val daily: List<DayStat>, val todayEventCount: Int)
@Serializable data class CareStep(val deviceId: String, val at: String, val period: String)

@Serializable
data class Home(
    val householdId: String, val householdName: String, val timezone: String, val currentUserId: String,
    val areas: List<Area>, val devices: List<Device>, val members: List<Member>, val contact: ContactRef,
    val stats: Stats, val latestEvent: Event? = null, val preferences: Preferences, val careLog: List<CareStep>,
)

@Serializable data class TestRequest(val requestId: String)
@Serializable data class TestAck(val type: String, val queued: Boolean)
@Serializable data class ApiErrorBody(val code: String, val message: String, val traceId: String? = null)

/** 推送长连接里的消息：FALL_ALERT / TEST 是持久推送，EVENT_UPDATED / HOME_UPDATED 是刷新提示。 */
@Serializable
data class PushMsg(val type: String, val eventId: String? = null, val title: String? = null, val body: String? = null)

class ApiException(val status: Int, val code: String, override val message: String) : Exception(message) {
    val isTimeout get() = code == "TIMEOUT"
    val isNetwork get() = status == 0
}

// ---------------- 客户端

class ApiClient(base: String, private val token: String) {
    val base = base.trimEnd('/')

    companion object {
        val json = Json { ignoreUnknownKeys = true; explicitNulls = false; encodeDefaults = true }
        val http: OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(8, TimeUnit.SECONDS).readTimeout(15, TimeUnit.SECONDS).writeTimeout(15, TimeUnit.SECONDS)
            .build()
        val stream: OkHttpClient = http.newBuilder().readTimeout(40, TimeUnit.SECONDS).build()
        private val JSON_TYPE = "application/json; charset=utf-8".toMediaType()
    }

    fun streamRequest(installationId: String): Request = Request.Builder()
        .url("$base/v1/me/stream?installationId=$installationId")
        .header("Authorization", "Bearer $token").header("Accept", "text/event-stream").build()

    suspend fun raw(method: String, path: String, body: String? = null): String = withContext(Dispatchers.IO) {
        val rb = Request.Builder().url(base + path).header("Authorization", "Bearer $token")
        when (method) {
            "GET" -> rb.get()
            else -> rb.method(method, (body ?: "{}").toRequestBody(JSON_TYPE))
        }
        try {
            http.newCall(rb.build()).execute().use { r ->
                val text = r.body?.string().orEmpty()
                if (r.isSuccessful) return@withContext text
                val err = runCatching { json.decodeFromString<ApiErrorBody>(text) }.getOrNull()
                throw ApiException(r.code, err?.code ?: "HTTP_${r.code}", err?.message ?: "服务返回 ${r.code}")
            }
        } catch (e: InterruptedIOException) {
            throw ApiException(0, "TIMEOUT", "网络超时，请检查连接后重试")
        } catch (e: IOException) {
            throw ApiException(0, "NETWORK", "连不上家庭服务（${base.removePrefix("http://")}），请检查网络")
        }
    }

    suspend fun home(): Home = json.decodeFromString(raw("GET", "/v1/home"))
    suspend fun rule(deviceId: String): Rule = json.decodeFromString(raw("GET", "/v1/devices/$deviceId/rule"))
    suspend fun updateRule(deviceId: String, r: WriteRule): Rule =
        json.decodeFromString(raw("PUT", "/v1/devices/$deviceId/rule", json.encodeToString(WriteRule.serializer(), r)))
    suspend fun updatePrefs(p: WritePreferences): Preferences =
        json.decodeFromString(raw("PUT", "/v1/me/notifications", json.encodeToString(WritePreferences.serializer(), p)))
    suspend fun events(cursor: String?): EventList =
        json.decodeFromString(raw("GET", "/v1/events?limit=20" + (cursor?.let { "&cursor=$it" } ?: "")))
    suspend fun event(id: String): Event = json.decodeFromString(raw("GET", "/v1/events/$id"))
    suspend fun act(id: String, a: EventAction): Event =
        json.decodeFromString(raw("POST", "/v1/events/$id/actions", json.encodeToString(EventAction.serializer(), a)))
    suspend fun contact(householdId: String): Contact =
        json.decodeFromString(raw("GET", "/v1/households/$householdId/contact"))
    suspend fun testNotification(requestId: String): TestAck =
        json.decodeFromString(raw("POST", "/v1/me/test-notification", json.encodeToString(TestRequest.serializer(), TestRequest(requestId))))
}
