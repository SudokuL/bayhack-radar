package com.familycare.app.ui

import com.familycare.app.Device
import com.familycare.app.Event
import com.familycare.app.Home
import com.familycare.app.Rule
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

/** 时间一律按家庭时区显示。 */
object Fmt {
    var zone: ZoneId = ZoneId.of("Asia/Shanghai")
    private val HM = DateTimeFormatter.ofPattern("HH:mm")

    fun at(s: String): ZonedDateTime = OffsetDateTime.parse(s).atZoneSameInstant(zone)
    fun hm(s: String?): String = s?.let { at(it).format(HM) } ?: "—"
    fun today(): LocalDate = ZonedDateTime.now(zone).toLocalDate()

    fun dayLabel(d: LocalDate): String {
        val t = today()
        return when (d) {
            t -> "今天"
            t.minusDays(1) -> "昨天"
            else -> if (d.year == t.year) "${d.monthValue}月${d.dayOfMonth}日" else "${d.year}年${d.monthValue}月${d.dayOfMonth}日"
        }
    }

    fun dayHm(s: String?): String = s?.let { "${dayLabel(at(it).toLocalDate())} ${hm(it)}" } ?: "—"

    fun greeting(): String = when (ZonedDateTime.now(zone).hour) {
        in 5..10 -> "早上好"; in 11..12 -> "中午好"; in 13..17 -> "下午好"; else -> "晚上好"
    }

    fun ago(s: String?): String {
        if (s == null) return "从未连接"
        val sec = (System.currentTimeMillis() / 1000 - OffsetDateTime.parse(s).toEpochSecond()).coerceAtLeast(0)
        return when {
            sec < 60 -> "刚刚"
            sec < 3600 -> "${sec / 60} 分钟前"
            sec < 86400 -> "${sec / 3600} 小时前"
            else -> dayHm(s)
        }
    }
}

fun Home.name(uid: String?): String = when (uid) {
    null -> "家人"
    currentUserId -> "我"
    else -> members.firstOrNull { it.userId == uid }?.name ?: "家人"
}

fun Home.isAdmin() = members.firstOrNull { it.userId == currentUserId }?.role == "ADMIN"

fun Event.statusText(h: Home?): String = when (status) {
    "PENDING" -> "等待确认"
    "PROCESSING" -> if (handlerId == h?.currentUserId) "我在处理" else "${h?.name(handlerId) ?: "家人"}正在处理"
    else -> "已确认平安"
}

/** 设备状态：在线 ≠ 看护中；离线不显示正常。 */
fun Device.stateText(): String = when {
    !online -> "设备离线"
    !monitoring -> "看护未开启"
    else -> "看护中"
}

fun Rule.isNightNow(): Boolean {
    val now = ZonedDateTime.now(ZoneId.of(timezone)).format(DateTimeFormatter.ofPattern("HH:mm"))
    return !(dayStart <= now && now < dayEnd)
}

/** 首页 / 设备页显示的提醒时长：用终端已生效的快照，缺失时标“等待设备同步”。 */
fun Device.appliedLimitText(): String {
    val r = appliedRule ?: return "等待设备同步"
    val w = if (r.isNightNow()) r.night else r.day
    return if (w.enabled) "${w.limitSec} 秒" else "已暂停"
}

fun Device.syncPending(): Boolean = appliedRuleVersion != rule.version

fun secHm(sec: Long): Pair<Long, Long> = sec / 3600 to (sec % 3600) / 60
