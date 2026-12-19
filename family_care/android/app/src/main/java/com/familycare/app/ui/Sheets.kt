package com.familycare.app.ui

import android.content.Intent
import android.os.Build
import android.provider.Settings as SysSettings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.familycare.app.AppVm
import com.familycare.app.Home
import com.familycare.app.Notifier
import com.familycare.app.R
import com.familycare.app.Screen
import com.familycare.app.Sheet

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SheetHost(vm: AppVm, h: Home) {
    val s = vm.sheet ?: return
    val state = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    ModalBottomSheet({ vm.sheet = null }, sheetState = state, containerColor = Color(0xFFFAFAFA), dragHandle = null,
        shape = RoundedCornerShape(topStart = 32.dp, topEnd = 32.dp)) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).navigationBarsPadding().padding(bottom = 16.dp)) {
            SheetBody(vm, h, s)
        }
    }
}

@Composable
private fun Head(vm: AppVm, title: String, sub: String? = null) {
    Row(Modifier.fillMaxWidth().padding(start = 22.dp, end = 18.dp, top = 22.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        T(title, 24.sp, weight = FontWeight.Bold, modifier = Modifier.weight(1f))
        RoundBtn(R.drawable.ic_x, { vm.sheet = null }, C.chip, size = 44.dp)
    }
    if (sub != null) T(sub, 15.sp, C.sub, modifier = Modifier.padding(horizontal = 22.dp, vertical = 6.dp), lineHeight = 23.sp)
}

@Composable
private fun Para(text: String) = T(text, 15.sp, C.sub, modifier = Modifier.padding(horizontal = 22.dp, vertical = 8.dp), lineHeight = 24.sp)

@Composable
private fun Gap(h: Int = 14) = Spacer(Modifier.height(h.dp))

@Composable
private fun ColumnScope.SheetBody(vm: AppVm, h: Home, s: Sheet) {
    val ctx = LocalContext.current
    val dev = h.devices.firstOrNull()
    fun go(sc: Screen) { vm.sheet = null; vm.push(sc) }
    when (s) {
        Sheet.FamilyMenu -> {
            Head(vm, h.householdName, "当前登录：${h.name(h.currentUserId)}${if (h.isAdmin()) "（管理员）" else ""}")
            Gap(6)
            val bound = h.areas.firstOrNull { it.deviceIds.isNotEmpty() }
            RowsCard(listOfNotNull(
                bound?.let { { ListRow(R.drawable.ic_sofa, it.name, "${it.deviceIds.size} 台看护终端", onClick = { go(Screen.Room(it.areaId)) }) } },
                { ListRow(R.drawable.ic_users, "共同看护", "${h.members.size} 人", onClick = { go(Screen.Members) }) },
                dev?.let { { ListRow(R.drawable.ic_clock, "倒地提醒", "分时段设置", onClick = { go(Screen.RuleSetting(it.deviceId)) }) } },
                { ListRow(R.drawable.ic_history, "看护记录", onClick = { go(Screen.Log) }) },
                { ListRow(R.drawable.ic_server, "家庭服务地址", com.familycare.app.Settings.server.removePrefix("http://"), "退出登录",
                    onClick = { vm.sheet = null; vm.logout() }) },
            ))
            Gap(18)
            PrimaryBtn("预览一条锁屏提醒", { vm.sheet = null; vm.sendTest() }, Modifier.padding(horizontal = 18.dp))
        }
        is Sheet.AreaInfo -> {
            Head(vm, s.areaName?.let { "${it}暂未绑定" } ?: "添加看护区域")
            Para(if (s.areaName == null) "添加新区域需要先在现场安装并配置一台看护终端（毫米波雷达节点）。本版本还没有配网和绑定入口，目前只有客厅已绑定。"
                 else "${s.areaName}还没有安装看护终端，这里不会显示任何监测结果。")
            Gap()
            val bound = h.areas.firstOrNull { it.deviceIds.isNotEmpty() }
            if (bound != null) PrimaryBtn("查看${bound.name}", { go(Screen.Room(bound.areaId)) }, Modifier.padding(horizontal = 18.dp))
        }
        is Sheet.RuleHelp -> {
            val r = vm.rules[s.deviceId]
            Head(vm, "提醒规则")
            Para("终端先识别到疑似倒地，并且人一直在地面上、连续未动超过设定时长，才会提醒家人。正常坐着、躺在床上不会触发。\n" +
                "触发后家里的终端会就地报警，同时推送到家人手机。提醒需要家人联系确认后手动结束，人自己起身也不会自动结案。")
            if (r != null) RowsCard(listOf(
                { ListRow(R.drawable.ic_sun, "日间 ${r.dayStart}–${r.dayEnd}", value = if (r.day.enabled) "${r.day.limitSec} 秒" else "已暂停",
                    onClick = { vm.nightTab = false; vm.sheet = null }) },
                { ListRow(R.drawable.ic_moon, "夜间 ${r.dayEnd}–次日 ${r.dayStart}", value = if (r.night.enabled) "${r.night.limitSec} 秒" else "已暂停",
                    onClick = { vm.nightTab = true; vm.sheet = null }) },
            ))
            Gap(18)
            PrimaryBtn("预览一条锁屏提醒", { vm.sheet = null; vm.sendTest() }, Modifier.padding(horizontal = 18.dp))
        }
        is Sheet.PauseConfirm -> {
            Head(vm, "暂停这个时段的提醒？")
            Para("暂停后，${if (s.night) "夜间" else "日间"}再检测到倒地将不会提醒家人。终端不会关机，已有的提醒仍可继续处理，另一个时段的设置不变。")
            Gap()
            PrimaryBtn("确认暂停", {
                vm.sheet = null
                vm.saveRule(s.deviceId, "已暂停，待设备同步") { if (s.night) it.copy(night = it.night.copy(enabled = false)) else it.copy(day = it.day.copy(enabled = false)) }
            }, Modifier.padding(horizontal = 18.dp))
        }
        is Sheet.Period -> {
            val r = vm.rules[s.deviceId] ?: return
            var a by remember { mutableStateOf(r.dayStart) }
            var b by remember { mutableStateOf(r.dayEnd) }
            var err by remember { mutableStateOf<String?>(null) }
            Head(vm, "设置生效时段", "设置日间的开始和结束，其余时间自动归入夜间。24 小时制，如 07:00。")
            Row(Modifier.padding(horizontal = 18.dp, vertical = 8.dp)) {
                OutlinedTextField(a, { a = it.take(5) }, Modifier.weight(1f), label = { T("日间开始", 13.sp, C.sub) }, singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                Spacer(Modifier.width(12.dp))
                OutlinedTextField(b, { b = it.take(5) }, Modifier.weight(1f), label = { T("日间结束", 13.sp, C.sub) }, singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
            }
            if (err != null) T(err!!, 14.sp, C.red, modifier = Modifier.padding(horizontal = 22.dp))
            Gap()
            PrimaryBtn("保存", {
                val ok = Regex("^([01]\\d|2[0-3]):[0-5]\\d$")
                err = when {
                    !ok.matches(a) || !ok.matches(b) -> "请按 HH:mm 填写，例如 07:00"
                    a >= b -> "开始时间要早于结束时间"
                    else -> null
                }
                if (err == null) { vm.sheet = null; vm.saveRule(s.deviceId) { it.copy(dayStart = a, dayEnd = b) } }
            }, Modifier.padding(horizontal = 18.dp))
        }
        is Sheet.SyncFamily -> {
            Head(vm, "同步给家人", "开启后，之后的倒地提醒会同时推送给下面所有授权家人；关闭时只推送第一联系人。")
            RowsCard(h.members.sortedBy { it.priority }.map { m ->
                { ListRow(R.drawable.ic_user_round, if (m.userId == h.currentUserId) "我" else m.name, if (m.priority == 1) "第一联系人" else null) }
            })
            Gap(18)
            PrimaryBtn("开启同步", { vm.sheet = null; vm.saveRule(s.deviceId, "已开启家人同步，待设备同步") { it.copy(syncFamily = true) } },
                Modifier.padding(horizontal = 18.dp))
        }
        Sheet.PhoneNotify -> {
            val on = Notifier.enabled(ctx)
            val bound = h.preferences.tokenBound
            val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { vm.syncNotify(true); vm.sheet = null }
            Head(vm, "手机通知")
            Para(when {
                on && bound -> "这台手机已开启通知并完成绑定。家里检测到倒地时会在锁屏上提醒你。\n要关闭，请到系统设置里关闭“家人看护”的通知。"
                on -> "系统已允许通知，但这台手机还没有绑定，点下面按钮完成绑定。"
                else -> "系统通知未开启，收不到倒地提醒。App 内的记录仍会保留，打开 App 时可以看到。"
            })
            Gap()
            when {
                on && !bound -> PrimaryBtn("绑定这台手机", { vm.syncNotify(true); vm.sheet = null }, Modifier.padding(horizontal = 18.dp))
                !on && Build.VERSION.SDK_INT >= 33 && !Notifier.enabled(ctx) ->
                    PrimaryBtn("开启通知", { launcher.launch(android.Manifest.permission.POST_NOTIFICATIONS) }, Modifier.padding(horizontal = 18.dp))
                else -> PrimaryBtn("打开系统设置", {
                    ctx.startActivity(Intent(SysSettings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(SysSettings.EXTRA_APP_PACKAGE, ctx.packageName))
                    vm.sheet = null
                }, Modifier.padding(horizontal = 18.dp))
            }
        }
        is Sheet.NotifyFamily -> {
            val e = vm.events[s.eventId] ?: return
            val others = h.members.filter { it.userId != h.currentUserId }.sortedBy { it.priority }
            Head(vm, "通知其他家人", "会给下面的家人手机发一条提醒，请他们一起关注。只表示已提交，能否送达取决于对方手机。")
            if (others.isEmpty()) Para("没有其他授权家人可以通知。")
            else RowsCard(others.map { m -> { ListRow(R.drawable.ic_user_round, m.name, if (m.role == "ADMIN") "管理员" else "家人") } })
            Gap(18)
            PrimaryBtn("确认通知", { vm.sheet = null; vm.act(e, "notify_family") }, Modifier.padding(horizontal = 18.dp),
                enabled = others.isNotEmpty() && !vm.busy, icon = R.drawable.ic_send)
        }
        is Sheet.ConfirmSafe -> {
            val e = vm.events[s.eventId] ?: return
            Head(vm, "已经确认${h.contact.name}平安？")
            Box(Modifier.fillMaxWidth(), Alignment.Center) { Art(R.drawable.art_safe, 130.dp, bg = Color(0xFFFAFAFA)) }
            Para("请联系家人核实情况后再确认。确认后，本次提醒将结束并保存到记录。")
            Gap()
            PrimaryBtn("确认平安，结束提醒", {
                vm.act(e, "resolve") { vm.sheet = null }
            }, Modifier.padding(horizontal = 18.dp), enabled = !vm.busy)
        }
        is Sheet.NoPhone -> {
            Head(vm, "联系${s.name}")
            Para("家庭资料里还没有${s.name}的电话号码，暂时无法直接拨号。可以先通知其他家人，或用其他方式联系。")
            Gap()
            SecondaryBtn("知道了", { vm.sheet = null }, Modifier.fillMaxWidth().padding(horizontal = 18.dp))
        }
        Sheet.Privacy -> {
            Head(vm, "隐私设置")
            Para("这个 App 只接收“是否疑似倒地”的结论，不读取、不显示任何画面、雷达波形或人体轨迹。\n" +
                "家里的终端以毫米波雷达测人体高度来判断倒地，不需要摄像头。终端本身是否带摄像头、摄像头开关以硬件为准，本 App 不能远程控制。")
            Gap()
            SecondaryBtn("知道了", { vm.sheet = null }, Modifier.fillMaxWidth().padding(horizontal = 18.dp))
        }
        is Sheet.Connection -> {
            val d = h.devices.firstOrNull { it.deviceId == s.deviceId } ?: return
            Head(vm, "设备连接")
            RowsCard(listOf(
                { ListRow(R.drawable.ic_wifi, "在线状态", value = if (d.online) "在线" else "离线") },
                { ListRow(R.drawable.ic_shield_check, "看护状态", value = d.stateText()) },
                { ListRow(R.drawable.ic_clock, "最近心跳", value = Fmt.ago(d.lastSeenAt)) },
                { ListRow(R.drawable.ic_network, "规则版本", value = "云端 v${d.rule.version} · 设备 v${d.appliedRuleVersion}") },
            ))
            Para("状态来自终端心跳。本版本不能在 App 里重新配网。")
        }
        Sheet.LogHelp -> {
            Head(vm, "关于看护记录")
            Para("· 看护时长只统计终端在线且正在看护的时间，多台终端同时看护不重复累加；离线时间不计入。它不代表家人的活动时长。\n" +
                "· 每条倒地提醒都需要家人人工确认平安后才结束，记录里保留检测、触发、接手、通知和确认的时间。\n" +
                "· 测试提醒只发给本机，不计入提醒次数。")
        }
        is Sheet.Permission -> {
            val m = h.members.firstOrNull { it.userId == s.userId } ?: return
            Head(vm, if (m.userId == h.currentUserId) "我的权限" else "${m.name}的权限")
            Para(if (m.role == "ADMIN") "管理员：可以查看和处理提醒，也可以修改倒地提醒时长、时段和家人同步。"
                 else "家人：可以查看和处理提醒（接手、通知家人、确认平安），不能修改终端的提醒规则。")
            Para("联系顺序：第 ${m.priority} 联系人。关闭家人同步时，新提醒只推送给第一联系人。本版本暂不支持在 App 里调整角色。")
        }
        Sheet.Invite -> {
            Head(vm, "邀请家人")
            Para("邀请功能暂未接入。目前家人账号由家庭服务预置。")
            Gap()
            SecondaryBtn("知道了", { vm.sheet = null }, Modifier.fillMaxWidth().padding(horizontal = 18.dp))
        }
    }
}
