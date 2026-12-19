package com.familycare.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.familycare.app.AppVm
import com.familycare.app.Event
import com.familycare.app.Home
import com.familycare.app.R
import com.familycare.app.Screen
import com.familycare.app.Sheet
import kotlinx.coroutines.delay
import java.time.LocalDate

// ---------------- P05 提醒详情 / P06 处理结果（同一路由，按最新状态切换）

@Composable
fun EventScreen(vm: AppVm, h: Home, eventId: String) {
    LaunchedEffect(eventId) {          // 页面显示时短时刷新，离开即停
        while (true) { delay(5000); vm.reloadEvent(eventId) }
    }
    val e = vm.events[eventId]
    val err = vm.eventErrors[eventId]
    Column(Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
        if (e == null) {
            TopBar("提醒详情", { vm.back() }, R.drawable.ic_history, { vm.push(Screen.Log) })
            Column(Modifier.fillMaxSize(), Arrangement.Center, Alignment.CenterHorizontally) {
                T(err ?: "正在读取提醒…", 15.sp, C.sub, align = TextAlign.Center, modifier = Modifier.padding(30.dp))
                if (err != null) PrimaryBtn("重试", { vm.reloadEvent(eventId) }, Modifier.padding(horizontal = 60.dp))
            }
            return@Column
        }
        if (e.status == "RESOLVED") DoneBody(vm, h, e) else PendingBody(vm, h, e, err)
    }
}

@Composable
private fun PendingBody(vm: AppVm, h: Home, e: Event, err: String?) {
    val mine = e.handlerId == h.currentUserId
    val other = e.status == "PROCESSING" && !mine
    val delayed = runCatching {
        java.time.Duration.between(Fmt.at(e.triggeredAt), Fmt.at(e.receivedAt)).seconds > 120
    }.getOrDefault(false)
    TopBar("提醒详情", { vm.back() }, R.drawable.ic_history, { vm.push(Screen.Log) })
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        if (err != null) Banner("刷新失败：$err。显示的可能不是最新状态", onClick = { vm.reloadEvent(e.eventId) })
        Column(Modifier.fillMaxWidth().padding(top = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Art(R.drawable.art_bell, 170.dp, bg = C.bg)
            Spacer(Modifier.height(10.dp))
            T(e.statusText(h), 16.sp, C.orangeText, FontWeight.Bold)
            Spacer(Modifier.height(6.dp))
            T("${e.areaName}疑似有人倒地", 30.sp, weight = FontWeight.Bold)
            Spacer(Modifier.height(8.dp))
            T("倒地后已超过 ${e.limitSec} 秒未动\n请立即联系${h.contact.name}确认情况", 16.sp, C.sub, align = TextAlign.Center, lineHeight = 25.sp)
        }
        CardBox(Modifier.fillMaxWidth().padding(18.dp)) {
            Column(Modifier.padding(horizontal = 20.dp, vertical = 14.dp)) {
                KV("看护区域", "${h.householdName} · ${e.areaName}")
                KV("提醒时间", Fmt.dayHm(e.triggeredAt))
                if (delayed) KV("收到时间", Fmt.dayHm(e.receivedAt) + "（延迟送达）", C.orangeText)
                KV("处理人", when { e.handlerId == null -> "尚未接手"; mine -> "我"; else -> h.name(e.handlerId) })
            }
        }
        Spacer(Modifier.weight(1f))
        Column(Modifier.padding(horizontal = 18.dp)) {
            PrimaryBtn("联系${h.contact.name}", { vm.call(h.householdId, h.contact.name) }, bg = C.orange, icon = R.drawable.ic_phone)
            Spacer(Modifier.height(12.dp))
            Row {
                SecondaryBtn(if (mine) "我在处理" else if (other) "${h.name(e.handlerId)}在处理" else "我来处理",
                    { vm.act(e, "claim") }, Modifier.weight(1f), enabled = e.status == "PENDING" && !vm.busy)
                Spacer(Modifier.width(12.dp))
                SecondaryBtn("通知家人", { vm.sheet = Sheet.NotifyFamily(e.eventId) }, Modifier.weight(1f),
                    enabled = h.members.size > 1)
            }
            Spacer(Modifier.height(8.dp))
            Row(Modifier.fillMaxWidth().clickable(enabled = !other) { vm.sheet = Sheet.ConfirmSafe(e.eventId) }.padding(14.dp),
                horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
                if (other) T("仅接手的${h.name(e.handlerId)}可以确认平安", 14.sp, C.sub)
                else { T("已确认平安", 17.sp, weight = FontWeight.Medium); Ic(R.drawable.ic_chevron_right, C.ink, 18.dp) }
            }
            Spacer(Modifier.height(10.dp))
        }
    }
}

@Composable
private fun KV(k: String, v: String, vc: Color = C.ink) = Row(Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
    T(k, 16.sp, C.sub, modifier = Modifier.weight(1f)); T(v, 16.sp, vc, FontWeight.Medium)
}

fun stepText(h: Home, kind: String, actor: String?): String = when (kind) {
    "DETECTED" -> "检测到疑似倒地"
    "TRIGGERED" -> "持续未动，触发提醒"
    "CLAIMED" -> "${h.name(actor)}接手处理"
    "FAMILY_NOTIFY_QUEUED" -> "${h.name(actor)}通知了其他家人"
    "RESOLVED" -> "${h.name(actor)}确认平安"
    else -> kind
}

@Composable
private fun DoneBody(vm: AppVm, h: Home, e: Event) {
    TopBar("处理结果", { vm.back() }, R.drawable.ic_history, { vm.push(Screen.Log) })
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), horizontalAlignment = Alignment.CenterHorizontally) {
        Art(R.drawable.art_safe, 170.dp, Modifier.padding(top = 10.dp), bg = C.bg)
        Spacer(Modifier.height(8.dp))
        T("本次提醒已结束", 15.sp, C.sub)
        Spacer(Modifier.height(4.dp))
        T("已确认平安", 30.sp, weight = FontWeight.Bold)
        Spacer(Modifier.height(8.dp))
        T("${h.householdName} · ${e.areaName}", 16.sp, C.sub)
        T("${Fmt.dayHm(e.resolvedAt)}　由${h.name(e.resolvedBy)}确认", 16.sp, C.sub)
        CardBox(Modifier.fillMaxWidth().padding(18.dp)) {
            Column(Modifier.padding(20.dp)) {
                T("处理记录", 18.sp, weight = FontWeight.Bold)
                Spacer(Modifier.height(10.dp))
                e.timeline.forEachIndexed { i, s ->
                    val last = i == e.timeline.lastIndex
                    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.height(44.dp)) {
                        Box(Modifier.width(14.dp).fillMaxSize(), Alignment.Center) {
                            Canvas(Modifier.fillMaxSize()) {
                                val x = size.width / 2
                                if (i > 0) drawLine(C.line, Offset(x, 0f), Offset(x, size.height / 2), 4f)
                                if (!last) drawLine(C.line, Offset(x, size.height / 2), Offset(x, size.height), 4f)
                            }
                            Dot(if (last) C.orange else C.faint, 10.dp)
                        }
                        Spacer(Modifier.width(14.dp))
                        T(Fmt.hm(s.at), 15.sp, C.sub); Spacer(Modifier.width(14.dp))
                        T(stepText(h, s.kind, s.actorId), 16.sp, weight = FontWeight.Medium)
                    }
                }
            }
        }
        Spacer(Modifier.height(16.dp))
        PrimaryBtn("回到首页", { vm.goHome() }, Modifier.padding(horizontal = 18.dp))
        Row(Modifier.clickable { vm.push(Screen.Log) }.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            T("查看全部记录", 16.sp); Ic(R.drawable.ic_chevron_right, C.ink, 18.dp)
        }
    }
}

// ---------------- P07 看护记录

private sealed interface LogRow { val at: String }
private data class EvRow(val e: Event) : LogRow { override val at get() = e.triggeredAt }
private data class CareRow(val period: String, override val at: String) : LogRow

@Composable
fun LogScreen(vm: AppVm, h: Home) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().navigationBarsPadding()) {
        TopBar("看护记录", { vm.back() }, R.drawable.ic_circle_help, { vm.sheet = Sheet.LogHelp })
        val total = h.stats.daily.sumOf { it.careSec.toLong() }
        val (hh, mm) = secHm(total)
        CardBox(Modifier.fillMaxWidth().padding(18.dp)) {
            Column(Modifier.padding(20.dp)) {
                T("近 7 日设备看护时长", 18.sp, weight = FontWeight.Bold)
                Row(verticalAlignment = Alignment.Bottom) {
                    Row(Modifier.weight(1f), verticalAlignment = Alignment.Bottom) {
                        T("$hh", 40.sp, weight = FontWeight.Bold); T(" 小时 ", 14.sp, modifier = Modifier.padding(bottom = 7.dp))
                        T("$mm", 40.sp, weight = FontWeight.Bold); T(" 分", 14.sp, modifier = Modifier.padding(bottom = 7.dp))
                    }
                    Bars(h.stats.daily.map { it.careSec }, Modifier.width(110.dp).height(46.dp), 12.dp, 4.dp)
                }
                Spacer(Modifier.height(8.dp))
                T("只统计设备开启看护的时间", 14.sp, C.sub)
            }
        }
        val err = vm.logError
        if (!vm.logLoaded) {
            T(err ?: "正在读取…", 15.sp, C.sub, modifier = Modifier.padding(24.dp))
            if (err != null) PrimaryBtn("重试", { vm.reloadLog() }, Modifier.padding(horizontal = 60.dp))
        } else {
            if (err != null) Banner("刷新失败：$err", onClick = { vm.reloadLog() })
            val rows: List<LogRow> = (vm.logItems.map { EvRow(it) } + h.careLog.map { CareRow(it.period, it.at) })
                .sortedByDescending { Fmt.at(it.at).toInstant() }
            if (vm.logItems.isEmpty()) T("暂无提醒", 15.sp, C.sub, modifier = Modifier.padding(start = 22.dp, top = 4.dp))
            val groups: Map<LocalDate, List<LogRow>> = rows.groupBy { Fmt.at(it.at).toLocalDate() }
            groups.forEach { (d, list) ->
                SectionLabel(Fmt.dayLabel(d))
                RowsCard(list.map { r ->
                    {
                        when (r) {
                            is EvRow -> {
                                val open = r.e.status != "RESOLVED"
                                ListRow(R.drawable.ic_bell, "${r.e.areaName}倒地提醒", Fmt.hm(r.e.triggeredAt), r.e.statusText(h),
                                    onClick = { vm.openEvent(r.e.eventId) }, iconTint = if (open) Color.White else C.ink,
                                    iconBg = if (open) C.orange else C.soft, valueColor = if (open) C.orangeText else C.sub)
                            }
                            is CareRow -> ListRow(if (r.period == "DAY") R.drawable.ic_sun else R.drawable.ic_moon,
                                if (r.period == "DAY") "日间看护已开启" else "夜间看护已开启", Fmt.hm(r.at))
                        }
                    }
                })
            }
            if (vm.logCursor != null)
                T("加载更多", 15.sp, C.sub, modifier = Modifier.fillMaxWidth().clickable { vm.moreLog() }.padding(16.dp), align = TextAlign.Center)
        }
        Spacer(Modifier.height(22.dp))
        PrimaryBtn("预览一条锁屏提醒", { vm.sendTest() }, Modifier.padding(horizontal = 18.dp))
        T("测试提醒只发给本机，不计入提醒次数", 13.sp, C.sub, modifier = Modifier.fillMaxWidth().padding(12.dp), align = TextAlign.Center)
        Spacer(Modifier.height(16.dp))
    }
}
