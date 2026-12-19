package com.familycare.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.familycare.app.AppVm
import com.familycare.app.LIMITS
import com.familycare.app.Home
import com.familycare.app.R
import com.familycare.app.Sheet
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

// ---------------- P02 倒地提醒

@Composable
fun RuleScreen(vm: AppVm, h: Home, deviceId: String) {
    val r = vm.rules[deviceId]
    val dev = h.devices.firstOrNull { it.deviceId == deviceId }
    val admin = h.isAdmin()
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().navigationBarsPadding()) {
        TopBar("倒地提醒", { vm.back() }, R.drawable.ic_settings, { vm.sheet = Sheet.RuleHelp(deviceId) })
        if (r == null) {
            T(vm.ruleError?.let { "读取规则失败：$it" } ?: "正在读取设备规则…", 15.sp, C.sub, modifier = Modifier.padding(24.dp))
            if (vm.ruleError != null) PrimaryBtn("重试", { vm.loadRule(deviceId) }, Modifier.padding(horizontal = 60.dp))
            return@Column
        }
        val night = vm.nightTab
        val w = if (night) r.night else r.day
        // 日间 / 夜间
        Row(Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 10.dp).height(56.dp).clip(RoundedCornerShape(28.dp)).background(C.card)) {
            listOf(false to "日间", true to "夜间").forEach { (n, label) ->
                Box(Modifier.weight(1f).fillMaxSize().clip(RoundedCornerShape(28.dp)).background(if (night == n) C.ink else Color.Transparent)
                    .clickable { vm.nightTab = n }, Alignment.Center) {
                    T(label, 18.sp, if (night == n) Color.White else C.sub, if (night == n) FontWeight.Bold else FontWeight.Normal)
                }
            }
        }
        // 同步状态（终端确认版本后才算生效）
        val synced = dev != null && dev.appliedRuleVersion == r.version
        val status = when {
            dev == null -> "未绑定设备"
            !dev.online -> "设备离线 · 最近更新 ${Fmt.ago(dev.lastSeenAt)}，修改会在设备上线后同步"
            synced -> "已生效 · 规则 v${r.version}"
            else -> "已保存，待设备同步（设备当前 v${dev.appliedRuleVersion}）"
        }
        Row(Modifier.fillMaxWidth().padding(horizontal = 22.dp), horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
            Dot(if (synced && dev?.online == true) Color(0xFF34A853) else C.orange); Spacer(Modifier.width(6.dp))
            T(status + if (vm.ruleSaving) " · 保存中…" else "", 13.sp, C.sub)
        }
        Dial(w.limitSec, w.enabled, admin && !vm.ruleSaving, { vm.setLimit(deviceId, night, it) })
        // 减 / 开关 / 加
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
            RoundBtn(R.drawable.ic_minus, { if (admin) vm.stepLimit(deviceId, night, -5) else vm.say("只有管理员能修改提醒时长") }, C.chip, size = 64.dp)
            Spacer(Modifier.width(26.dp))
            RoundBtn(R.drawable.ic_power, {
                when {
                    !admin -> vm.say("只有管理员能暂停或开启提醒")
                    w.enabled -> vm.sheet = Sheet.PauseConfirm(deviceId, night)
                    else -> vm.saveRule(deviceId, "已重新开启，待设备同步") { if (night) it.copy(night = it.night.copy(enabled = true)) else it.copy(day = it.day.copy(enabled = true)) }
                }
            }, if (w.enabled) C.orange else C.chip, if (w.enabled) Color.White else C.sub, 78.dp)
            Spacer(Modifier.width(26.dp))
            RoundBtn(R.drawable.ic_plus, { if (admin) vm.stepLimit(deviceId, night, 5) else vm.say("只有管理员能修改提醒时长") }, C.chip, size = 64.dp)
        }
        if (!admin) T("你是普通看护人，可以查看规则；修改需要管理员", 13.sp, C.sub,
            modifier = Modifier.fillMaxWidth().padding(top = 10.dp), align = androidx.compose.ui.text.style.TextAlign.Center)
        // 提醒方式
        T("提醒方式", 24.sp, weight = FontWeight.Bold, modifier = Modifier.padding(start = 20.dp, top = 22.dp, bottom = 14.dp))
        val p = h.preferences
        val notifyOn = p.permission == "GRANTED" && p.tokenBound
        Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp), horizontalArrangement = Arrangement.SpaceBetween) {
            Opt("手机通知", R.drawable.ic_bell, notifyOn) { vm.sheet = Sheet.PhoneNotify }
            Opt("铃声", R.drawable.ic_volume_2, p.sound) { vm.setPrefs(!p.sound, p.vibration) }
            Opt("振动", R.drawable.ic_vibrate, p.vibration) { vm.setPrefs(p.sound, !p.vibration) }
            Opt("家人同步", R.drawable.ic_users_round, r.syncFamily) {
                when {
                    !admin -> vm.say("只有管理员能修改家人同步")
                    r.syncFamily -> vm.saveRule(deviceId, "已关闭自动同步，之后只通知第一联系人") { it.copy(syncFamily = false) }
                    else -> vm.sheet = Sheet.SyncFamily(deviceId)
                }
            }
        }
        T("铃声和振动只影响你这台手机的通知，不控制家里终端的报警声", 12.sp, C.sub, modifier = Modifier.padding(horizontal = 22.dp, vertical = 10.dp))
        // 生效时段
        Row(Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 8.dp).clip(RoundedCornerShape(30.dp)).background(C.chip)
            .clickable { if (admin) vm.sheet = Sheet.Period(deviceId) else vm.say("只有管理员能修改生效时段") }.padding(12.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(52.dp).clip(CircleShape).background(C.soft), Alignment.Center) { Ic(R.drawable.ic_clock) }
            Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                T(if (night) "夜间时段" else "生效时段", 18.sp, weight = FontWeight.Bold)
                T(if (night) "${r.dayEnd} – 次日 ${r.dayStart}" else "${r.dayStart} – ${r.dayEnd}", 14.sp, C.sub)
            }
            Box(Modifier.size(50.dp).clip(CircleShape).background(C.ink), Alignment.Center) { Ic(R.drawable.ic_plus, Color.White) }
        }
        Spacer(Modifier.height(20.dp))
    }
}

@Composable
private fun Opt(label: String, icon: Int, on: Boolean, onClick: () -> Unit) =
    Column(Modifier.width(82.dp).clickable(onClick = onClick), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(74.dp).clip(CircleShape).background(if (on) C.card else C.chip), Alignment.Center) {
            Ic(icon, if (on) C.ink else C.faint, 26.dp)
            if (on) Box(Modifier.align(Alignment.BottomCenter).padding(bottom = 12.dp)) { Dot(C.orange, 7.dp) }
        }
        Spacer(Modifier.height(8.dp))
        T(label, 15.sp, if (on) C.ink else C.sub)
    }

/** 圆环：上半圈按档位均分（3、5、10 … 90 秒）。拖动只预览，松手按最近档位提交。 */
@Composable
fun Dial(value: Int, enabled: Boolean, editable: Boolean, onCommit: (Int) -> Unit) {
    var drag by remember { mutableStateOf<Int?>(null) }
    val v = drag ?: value
    val density = LocalDensity.current
    fun valueAt(o: Offset, w: Float, hgt: Float): Int {
        var a = Math.toDegrees(atan2((o.y - hgt / 2).toDouble(), (o.x - w / 2).toDouble())).toFloat()
        if (a < 0) a += 360f
        val frac = when {
            a >= 180f -> (a - 180f) / 180f
            a < 90f -> 1f
            else -> 0f
        }
        return LIMITS[(frac * LIMITS.lastIndex).roundToInt().coerceIn(0, LIMITS.lastIndex)]
    }
    Box(Modifier.fillMaxWidth().height(372.dp).padding(top = 18.dp), Alignment.Center) {
        val sizeDp = 290.dp
        Canvas(Modifier.size(sizeDp)
            .pointerInput(editable) {
                if (!editable) return@pointerInput
                detectDragGestures(
                    onDragStart = { drag = valueAt(it, size.width.toFloat(), size.height.toFloat()) },
                    onDragEnd = { drag?.let { if (it != value) onCommit(it) }; drag = null },
                    onDragCancel = { drag = null },
                ) { ch, _ -> drag = valueAt(ch.position, size.width.toFloat(), size.height.toFloat()) }
            }
            .pointerInput(editable, value) {
                if (!editable) return@pointerInput
                detectTapGestures { val n = valueAt(it, size.width.toFloat(), size.height.toFloat()); if (n != value) onCommit(n) }
            }) {
            val stroke = with(density) { 24.dp.toPx() }
            val rad = size.minDimension / 2 - with(density) { 36.dp.toPx() }
            val c = Offset(size.width / 2, size.height / 2)
            val tl = Offset(c.x - rad, c.y - rad)
            val sz = Size(rad * 2, rad * 2)
            val on = if (enabled) C.orange else C.faint
            drawCircle(if (enabled) Color(0xFFFFF7F1) else Color(0xFFF7F7F7), rad - stroke / 2, c)
            drawArc(if (enabled) Color(0xFFFBE2D2) else C.chip, 0f, 360f, false, tl, sz, style = Stroke(stroke))
            val idx = LIMITS.indexOf(v).let { if (it < 0) LIMITS.indexOfFirst { l -> l >= v }.coerceAtLeast(0) else it }
            val sweep = idx.toFloat() / LIMITS.lastIndex * 180f
            drawArc(Brush.sweepGradient(listOf(on.copy(alpha = 0.5f), on, on), c), 180f, sweep.coerceAtLeast(0.5f), false, tl, sz,
                style = Stroke(stroke, cap = StrokeCap.Round))
            // 刻度
            for (i in 0..LIMITS.lastIndex) {
                val a = Math.toRadians(180.0 + i * 180.0 / LIMITS.lastIndex)
                val r1 = rad + stroke / 2 + with(density) { 6.dp.toPx() }
                val r2 = r1 + with(density) { (if (LIMITS[i] in listOf(3, 30, 60, 90)) 12.dp else 7.dp).toPx() }
                drawLine(C.faint, Offset(c.x + r1 * cos(a).toFloat(), c.y + r1 * sin(a).toFloat()),
                    Offset(c.x + r2 * cos(a).toFloat(), c.y + r2 * sin(a).toFloat()), 3f)
            }
            // 旋钮
            val ka = Math.toRadians(180.0 + sweep)
            val k = Offset(c.x + rad * cos(ka).toFloat(), c.y + rad * sin(ka).toFloat())
            drawCircle(Color.White, stroke * 0.95f, k)
            drawCircle(if (enabled) C.ink else C.faint, stroke * 0.7f, k)
        }
        // 刻度数字：按角度放在刻度线外侧
        Box(Modifier.size(sizeDp + 70.dp)) {
            listOf(3, 30, 60, 90).forEach { n ->
                val ang = Math.toRadians(180.0 + LIMITS.indexOf(n) * 180.0 / LIMITS.lastIndex)
                val rr = 162.0
                T("$n", 14.sp, if (n == v) C.ink else C.sub, if (n == v) FontWeight.Bold else FontWeight.Normal,
                    Modifier.align(Alignment.Center).offset((rr * cos(ang)).dp, (rr * sin(ang)).dp - 2.dp))
            }
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            T("倒地后持续未动", 15.sp, C.sub)
            Row(verticalAlignment = Alignment.Bottom) {
                T("$v", 64.sp, if (enabled) C.ink else C.faint, FontWeight.Bold)
                T("秒", 18.sp, weight = FontWeight.Bold, modifier = Modifier.padding(bottom = 12.dp, start = 4.dp))
            }
            T(if (enabled) "超时立即提醒" else "此时段已暂停", 14.sp, if (enabled) C.sub else C.orangeText)
        }
    }
}
